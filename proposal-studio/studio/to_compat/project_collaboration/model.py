from typing import Literal

from pydantic import BaseModel, Field, ConfigDict, model_validator
from xml.etree import ElementTree as ET
from .traceability import Screen, Endpoint, Trace
from ..project_design.specification import Hardware, Layer, Role, SourceFile, TimingSignal

class ClassNode(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^c_[a-zA-Z0-9_]{1,50}$')
    name: str = Field(min_length=1,max_length=100)
    attributes: list[str] = Field(default_factory=list,max_length=30)
    layer: Layer = 'unassigned'
    role: Role = 'unassigned'
    source_ref: str = Field(default='', max_length=220)
    x: int = Field(default=0,ge=0,le=2000)
    y: int = Field(default=0,ge=0,le=2000)

class Relation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: str
    target: str

class WorkflowStep(BaseModel):
    model_config = ConfigDict(extra='forbid')

    id: str = Field(pattern=r'^step_[a-zA-Z0-9_]{1,50}$')
    label: str = Field(min_length=1, max_length=80)
    lane: Literal['customer', 'system']
    kind: Literal['task', 'retry', 'decision', 'end'] = 'task'
    next_id: str | None = None
    failure_id: str | None = None


class UseCase(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^uc_[a-zA-Z0-9_]{1,50}$')
    name: str = Field(min_length=1,max_length=100)
    actor: str = Field(min_length=1,max_length=100)
    precondition: str = Field(default='',max_length=1000)
    flow: str = Field(default='',max_length=4000)
    exception: str = Field(default='',max_length=2000)
    workflow: list[WorkflowStep] = Field(default_factory=list, max_length=24)

    @model_validator(mode='after')
    def validate_workflow(self):
        ids = {step.id for step in self.workflow}
        if len(ids) != len(self.workflow):
            raise ValueError('業務フローに同じステップIDが複数あります')
        for step in self.workflow:
            if any(target is not None and (target == step.id or target not in ids)
                   for target in (step.next_id, step.failure_id)):
                raise ValueError('業務フローの接続先が不正です')
            if step.failure_id is not None and step.kind != 'decision':
                raise ValueError('失敗時の接続先には判定ステップが必要です')
            if step.kind == 'end' and step.next_id is not None:
                raise ValueError('終了ステップに接続先は設定できません')
        # A return to an earlier step is valid. It represents a retry path.
        return self


class Proposal(BaseModel):
    model_config = ConfigDict(extra='forbid')

    title: str = Field(default='', max_length=120)
    audience: str = Field(default='', max_length=1000)
    goals: str = Field(default='', max_length=4000)
    scope: str = Field(default='', max_length=4000)
    acceptance: str = Field(default='', max_length=4000)


class Document(BaseModel):
    model_config = ConfigDict(extra='forbid')
    proposal: Proposal = Field(default_factory=Proposal)
    overview: str = Field(default='',max_length=20000)
    hardware: Hardware = Field(default_factory=Hardware)
    source_files: list[SourceFile] = Field(default_factory=list, max_length=40)
    source_draft: str = Field(default='', max_length=300_000)
    timing: list[TimingSignal] = Field(default_factory=list, max_length=12)
    usecases: str = Field(default='',max_length=20000)
    usecase_items: list[UseCase] = Field(default_factory=list,max_length=40)
    classes: list[ClassNode] = Field(default_factory=list,max_length=60)
    relationships: list[Relation] = Field(default_factory=list,max_length=120)
    screens: list[Screen] = Field(default_factory=list,max_length=100)
    endpoints: list[Endpoint] = Field(default_factory=list,max_length=100)
    traces: list[Trace] = Field(default_factory=list,max_length=400)
    @model_validator(mode='after')
    def validate_graph(self):
        if len({item.path for item in self.source_files}) != len(self.source_files):
            raise ValueError('解析済みソースのパスが重複しています')
        if len({u.id for u in self.usecase_items}) != len(self.usecase_items): raise ValueError('Duplicate use case ID')
        ids = {c.id for c in self.classes}
        if len(ids)!=len(self.classes): raise ValueError('Duplicate class ID')
        if any(len(a)>100 for c in self.classes for a in c.attributes): raise ValueError('Attribute too long')
        if any(r.source not in ids or r.target not in ids for r in self.relationships): raise ValueError('Unknown class reference')
        if len({(r.source,r.target) for r in self.relationships})!=len(self.relationships): raise ValueError('Duplicate relationship')
        for items in (self.screens,self.endpoints):
            if len({x.id for x in items}) != len(items): raise ValueError('Duplicate design ID')
        if len({(x.method,x.path) for x in self.endpoints}) != len(self.endpoints): raise ValueError('Duplicate endpoint')
        if len({(x.usecase_id,x.target_type,x.target_id) for x in self.traces}) != len(self.traces): raise ValueError('Duplicate trace')
        # Keep stale references visible for repair instead of silently dropping them.
        return self

XMI='http://www.omg.org/spec/XMI/20110701'
UML='http://www.omg.org/spec/UML/20110701'
ET.register_namespace('xmi',XMI); ET.register_namespace('uml',UML)
def export_xmi(doc: Document) -> bytes:
    root=ET.Element(f'{{{XMI}}}XMI',{f'{{{XMI}}}version':'2.4.1'})
    m=ET.SubElement(root,f'{{{UML}}}Model',{f'{{{XMI}}}id':'model_1','name':'ToProject'})
    def element(parent,tag,id,typ=None,**kw):
        attrs={f'{{{XMI}}}id':id,**kw}
        if typ: attrs[f'{{{XMI}}}type']='uml:'+typ
        return ET.SubElement(parent,tag,attrs)
    for c in doc.classes:
        n=element(m,'packagedElement',c.id,'Class',name=c.name)
        for i,a in enumerate(c.attributes): element(n,'ownedAttribute',f'attr_{c.id}_{i}',name=a)
    for i,r in enumerate(doc.relationships):
        aid=f'assoc_{i}'; ends=[f'{aid}_a',f'{aid}_b']
        a=element(m,'packagedElement',aid,'Association',memberEnd=' '.join(ends))
        for e,t in zip(ends,[r.source,r.target]): element(a,'ownedEnd',e,type=t,association=aid)
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)
