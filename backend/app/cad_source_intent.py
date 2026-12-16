"""Recognize explicit preview-only intent, preserving every other source clause."""
import re


def partition_preview_intent(source):
    evidence=[]
    # Only separate complete delivery clauses. Keep coordinates, geometry
    # restrictions and any subsequent positive device action in the source.
    pattern=(r'(?P<boundary>^|[。；;，,、\n])(?P<intent>[^\S\n]*'
             r'(?:(?:只|仅)(?:生成)?预览[，,、][^\S\n]*)?'
             r'不(?:要)?(?:执行|启动)小车)(?=[^\S\n]*(?:[。；;，,\n]|$))')
    def consume(match):
        kind='preview_only' if '预览' in match['intent'] else 'no_device_execution'
        evidence.append({'kind':kind,'start':match.start('intent'),'end':match.end('intent'),
                         'text':match['intent'],'scope':'delivery_intent_only'})
        return match['boundary']
    return re.sub(pattern,consume,source),evidence
def partition_outline_scope(text, nouns, *, source=None):
    """Extract only measurable output restrictions for an explicit noun set."""
    import re
    evidence=[];source=text if source is None else source;cursor=0
    names='|'.join(re.escape(n) for n in sorted(nouns,key=len,reverse=True))
    exclusive=r'(?:不要(?:增加|添加)?|不(?:增加|添加|加))(?:其他|任何)(?:图形(?:或标注)?|线条(?:和|或)标注)|不要(?:增加|添加)?(?:连接线或标注|标注或连接线)'
    pattern=(r'(?:只要|只保留|仅保留|只画)(?P<subject>'+names
             +r')(?:的)?(?:轮廓|外边界)|(?:图纸里|图纸中|图中)?(?:只有|只保留|仅保留|只画)(?:这)?(?:一|1)?个(?P<only_subject>'+names
             +r')(?=$|[，,。；;\s])|'+exclusive+r'|(?:不要|不加)(?:任何|尺寸)?标注|不标尺寸')
    for m in re.finditer(pattern,text):
        start=source.find(m[0],cursor)
        if start<0:raise ValueError('output restriction lost original source')
        cursor=start+len(m[0])
        kind=('outline_only' if m['subject'] else 'single_object' if m['only_subject']
              else 'no_extra_geometry' if re.fullmatch(exclusive,m[0]) else 'no_annotations')
        evidence.append({'kind':kind,'subject':m['subject'] or m['only_subject'],
                         'no_annotations':True,
                         'text':m[0],'start':start,'end':cursor,'source_text':source})
    return re.sub(pattern,' ',text),evidence


def verify_output_restrictions(geometries, intents):
    """No annotation may be hidden by the geometry-only measurement filter."""
    from .cad_structure_contract import StructureContractError
    intents=[i for i in intents if i.get('kind') in {'outline_only','no_annotations'} or i.get('no_annotations')]
    if not intents:return []
    annotations=[g.get('id') for g in geometries if g.get('selected') is not False and
                 (g.get('role')=='annotation' or g.get('type') in {'text','mtext','dimension','leader'})]
    if annotations:raise StructureContractError('原文要求仅轮廓或无标注，但存在标注图元',{'geometry_ids':annotations})
    return [{'field':'no_visible_annotations','status':'passed','source_evidence':intents}]



