"""Restricted UML subset importer. Preview only; never writes to storage."""
import hashlib
from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
from .model import Document, XMI, UML


def import_xmi(raw: bytes) -> Document:
    if not raw or len(raw) > 262144:
        raise ValueError('XMI size outside limit')
    try:
        root = SafeET.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ParseError, DefusedXmlException) as exc:
        raise ValueError('Invalid or unsafe XML') from exc
    if root.tag != f'{{{XMI}}}XMI' or len(root) != 1 or root[0].tag != f'{{{UML}}}Model':
        raise ValueError('Unsupported XMI namespace or model structure')
    model = root[0]; ids = {}; seen = set(); classes = []; relationships = []; associations = []
    def check_id(node):
        ident = node.get(f'{{{XMI}}}id')
        if not ident or ident in seen or len(ident)>256:
            raise ValueError('Missing or duplicate XMI ID')
        seen.add(ident); return ident
    def attrs(node, allowed):
        if set(node.attrib) - set(allowed) - {f'{{{XMI}}}id',f'{{{XMI}}}type'}:
            raise ValueError('Unsupported XMI attribute')
    check_id(model); attrs(model, ['name'])
    for node in model:
        ident = check_id(node)
        if node.tag != 'packagedElement': raise ValueError('Unsupported model element')
        kind = node.get(f'{{{XMI}}}type')
        if kind == 'uml:Class':
            attrs(node,['name']); cid = 'c_'+hashlib.sha256(ident.encode()).hexdigest()[:32]; ids[ident]=cid
            attributes=[]
            for a in node:
                if a.tag!='ownedAttribute' or len(a): raise ValueError('Unsupported class feature')
                check_id(a); attrs(a,['name']); attributes.append(a.get('name',''))
            if any(not a for a in attributes): raise ValueError('Unnamed attribute')
            i=len(classes); classes.append(dict(id=cid,name=node.get('name',''),attributes=attributes,x=20+i%4*190,y=20+i//4*120))
        elif kind == 'uml:Association':
            attrs(node,['memberEnd']); associations.append((ident,node))
        else: raise ValueError('Unsupported UML element: '+str(kind)[:100])
    for ident,node in associations:
        ends={}
        for e in node:
            if e.tag!='ownedEnd' or len(e): raise ValueError('Unsupported association feature')
            eid=check_id(e); attrs(e,['type','association'])
            if e.get('association')!=ident or e.get('type') not in ids: raise ValueError('Invalid association reference')
            ends[eid]=ids[e.get('type')]
        refs=node.get('memberEnd','').split()
        if len(ends)!=2 or len(refs)!=2 or set(refs)!=set(ends): raise ValueError('Only binary associations supported')
        relationships.append(dict(source=ends[refs[0]],target=ends[refs[1]]))
    return Document(classes=classes,relationships=relationships)
