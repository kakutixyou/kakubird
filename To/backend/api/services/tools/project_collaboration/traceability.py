"""Design-only traceability. Never invokes described endpoints."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class Screen(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^scr_[a-zA-Z0-9_]{1,50}$')
    name: str = Field(min_length=1,max_length=100)
    action: str = Field(default='',max_length=200)

class Transition(BaseModel):
    model_config = ConfigDict(extra='forbid')
    field: str = Field(max_length=100)
    from_value: str = Field(max_length=100)
    to_value: str = Field(max_length=100)


class Endpoint(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^api_[a-zA-Z0-9_]{1,50}$')
    method: Literal['GET','POST','PUT','PATCH','DELETE'] = 'GET'
    path: str = Field(min_length=1,max_length=200,pattern=r'^/[a-zA-Z0-9_/{}/.-]*$')
    entity_id: str | None = Field(default=None, pattern=r'^c_[a-zA-Z0-9_]{1,50}$')
    transition: Transition | None = None

class Trace(BaseModel):
    model_config = ConfigDict(extra='forbid')
    usecase_id: str = Field(pattern=r'^uc_[a-zA-Z0-9_]{1,50}$')
    target_type: Literal['screen','class','api']
    target_id: str = Field(pattern=r'^[a-zA-Z0-9_]{1,64}$')


def review(doc):
    targets={'screen':{x.id for x in doc.screens},'class':{x.id for x in doc.classes},'api':{x.id for x in doc.endpoints}}
    uc_ids={u.id for u in doc.usecase_items}
    issues=[]; valid=set(); used=set()
    def issue(code,subject,message):
        issues.append(dict(code=code,subject=subject,message=message))
    for t in doc.traces:
        if t.usecase_id not in uc_ids or t.target_id not in targets[t.target_type]:
            issue('dangling_reference',t.usecase_id,f'参照先が存在しません: {t.target_type} / {t.target_id}')
        else:
            valid.add((t.usecase_id,t.target_type)); used.add((t.target_type,t.target_id))
    if not uc_ids: issue('no_usecases','document','構造化UCがありません')
    for u in doc.usecase_items:
        for k,label in [('screen','画面'),('class','クラス'),('api','API')]:
            if (u.id,k) not in valid: issue('missing_'+k,u.id,f'{u.name}: {label}との対応が未登録（不要な場合もあります）')
        if not u.flow.strip(): issue('missing_flow',u.id,f'{u.name}: 基本フロー未記入')
        if not u.exception.strip(): issue('missing_exception',u.id,f'{u.name}: 例外フロー未記入')
    for k,ids in targets.items():
        for id in sorted(ids):
            if (k,id) not in used: issue('unlinked_'+k,id,'UCとの対応が未登録（不要な場合もあります）')
    for s in doc.screens:
        if not s.action.strip(): issue('missing_action',s.id,'画面操作が未記入')
    return {'issues':issues,'usecase_count':len(uc_ids),'linked_pairs':len(valid),'possible_pairs':len(uc_ids)*3}
