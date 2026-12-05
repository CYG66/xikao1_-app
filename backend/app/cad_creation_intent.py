"""Sentence-local creation scope, independent of supported geometry names."""
import re


# Shared by creation routing and source declaration consumption. Demand
# phrases require an explicit quantified primitive, not an edit verb.
CREATION_COMMAND_PREFIX=(r'(?:(?:现在|接下来)\s*)?(?:请帮我|帮我|请|给我|麻烦|我想|我希望)?\s*(?:(?:(?:我)?(?:需要|想要)|只要)'
    r'(?=[一二两三四五六七八九十\d]+(?:个|条)(?:独立|同心|完整|闭合|的)*(?:圆形|圆|矩形|线段|多边形))'
    r'|生成|创建|新建|绘制|画出|画|设计)')


def partition_creation_timing(source):
    """Classify an affirmative command's timing, retaining original offsets.

    No geometry clause or negative/conditional instruction is consumed.
    """
    evidence=[]
    pattern=r'(?:^|[。；;\n])\s*(?P<timing>现在|接下来)\s*(?='+CREATION_COMMAND_PREFIX+r')'
    def consume(match):
        start,end=match.span('timing')
        evidence.append({'kind':'creation_timing','scope':'interaction_only',
                         'text':source[start:end],'start':start,'end':end})
        return match[0][:start-match.start()]+' '*(end-start)+match[0][end-match.start():]
    return re.sub(pattern,consume,source),evidence


def primitive_creation_clauses(source):
    """Explicit singular declarations shared by scalar scope and measurement.

    Preserve the original spans and unparsed body. This does not infer
    coordinates, construct geometry, or consume unknown conditions.
    """
    from .cad_length_units import LENGTH_UNIT_PATTERN
    pattern=(r'(?:^|[；;。\n])\s*'
        r'(?:坐标单位(?:为|是|[:：])?\s*'+LENGTH_UNIT_PATTERN+r'[，,\s]+)?'
        r'(?:再|然后|接着|另外)?\s*'+CREATION_COMMAND_PREFIX+r'\s*'
        r'(?:[一1]\s*(?:个|条)\s*)?(?:独立(?:的)?\s*)?'
        r'(?P<kind>圆弧|圆形|圆|矩形|长方形|线段)[，,\s]+'
        r'(?P<body>[^；;。\n]+)')
    matches=list(re.finditer(pattern,source,re.I));result=[]
    kinds=[{'圆形':'圆','长方形':'矩形'}.get(m['kind'],m['kind']) for m in matches]
    for m,kind in zip(matches,kinds):
        start=m.start()
        while start<m.end() and source[start] in '；;。\n \t':start+=1
        result.append({'subject':kind if kinds.count(kind)==1 else f'{kind}@{start}',
            'kind':kind,'body':m['body'],'start':start,'end':m.end(),
            'body_start':m.start('body'),'evidence':source[start:m.end()].strip()})
    return result


def has_compound_primitives(message: str) -> bool:
    """Decline partial primitive parsers for explicitly composite drawings.

    This recognizes geometry vocabulary, not everyday object names, and
    never constructs geometry or infers an unstated component count.
    """
    if len(local_creation_objects(message)) >= 2:
        return True
    if re.search(r"墙体|屋顶|房屋|门窗|灯箱|表盘|刻度|眼睛|嘴巴|灯珠", message):
        return True
    kinds = sum(bool(re.search(pattern, message)) for pattern in (
        r"矩形|长方形|正方形", r"圆(?!弧)|圆形", r"圆弧", r"三角形",
        r"线段|刻度线|时针|分针", r"五角星|多边形",
    ))
    repeated=bool(re.search(r'(?:两|[二三四五六七八九十]|[2-9])(?:条|个|块|组)?[^，。；;]{0,12}(?:矩形|圆形|圆|线段|多边形)',message)
        and re.search(r'交叉|相交|叠加|组合|拼接|阵列|各|并排',message))
    repeated = repeated or bool(local_creation_objects(message) and re.search(
        r'^'+CREATION_COMMAND_PREFIX+r'\s*(?:两|[二三四五六七八九十]|[2-9]\d*|1\d+)个(?:独立|同心)?(?:圆形|圆|矩形)',message))
    return kinds >= 2 or repeated


def local_creation_objects(message: str) -> list[str]:
    source = re.sub(r"^\s*新建\s*CAD\s*图纸[：:]\s*", "", message.strip(), flags=re.I)
    source = re.sub(r'^(?:请)?在(?:同一张|一张|同一幅)(?:图纸|图)(?:中|上)?\s*', '', source)
    # A quantified drawing specification is a new request even without 画.
    # Historical/edit phrases still go through the reference checks below.
    # Inverted construction grammar still declares a new local object.
    source = re.sub(r'^(?:请)?以\s*[（(][^()（）]+[）)]\s*为(?:圆心|中心)作', '画', source)
    declared = re.match(r'(?P<name>[\w\u4e00-\u9fff]{1,24}?)(?=左下角|圆心|起点)', source)
    if (declared and not re.search(r'刚才|之前|上一|当前|已有|原有|另一个', source)
            and re.search(r'(?:^|[。；;\n])\s*(?:请|帮我)?(?:画出|绘制|生成|创建)(?:这个|该)'
                          + re.escape(declared['name']) + r'(?=[，,。；;\n]|$)', source)):
        return [declared['name']]
    # Parameters may precede their creation declaration. Bind the noun from
    # that explicit declaration, rather than inferring it from a dimension.
    declarations=list(re.finditer(
        r'(?:^|[。；;\n])\s*'+CREATION_COMMAND_PREFIX,source))
    if len(declarations)==1 and declarations[0].start()>0:
        prefix=source[:declarations[0].start()]
        if (re.match(r'^(?:圆心|中心|左下角|起点|终点|宽度|高度|宽|高|半径|直径)',prefix)
                and not re.search(r'刚才|之前|上一|当前|已有|原有|另一个|这个|那个|它',prefix)):
            return local_creation_objects(source[declarations[0].start():].lstrip('。；;\n '))
    # Do not split a creation sentence at the comma inside a coordinate pair,
    # e.g. ``画一条线段从(0,0)到(5,3)``.  The old first-comma split reduced the
    # head to ``画一条线段从(0`` and made the deterministic route believe that
    # no local creation object had been requested.  Split only at top-level
    # clause punctuation; commas inside (), [], or Chinese brackets belong to
    # the geometry expression.
    depth = 0
    cut = len(source)
    opening = "([{（【"
    closing = ")] }）】".replace(" ", "")
    for index, char in enumerate(source):
        if char in opening:
            depth += 1
        elif char in closing:
            depth = max(0, depth - 1)
        elif depth == 0 and char in "，,。；;\n":
            cut = index
            break
    head = source[:cut]
    if not re.match(r'^'+CREATION_COMMAND_PREFIX, head):
        return []
    if re.match(r'^(?:请)?只要',head) and re.search(r'就|的话|保持|移动|修改|删除|旋转|缩放',head):
        return []
    if re.search(r"它|这个|那个|刚才|之前|上一|当前|已有|原有|再|相同|一样", head):
        return []
    body = re.sub(r'^'+CREATION_COMMAND_PREFIX+r'\s*', '', head)
    return [name for part in re.split(r"和|与|及", body)
            if (name := re.sub(r"^[一二两三四五六七八九十\d]+\s*(?:个|条|朵|张|颗|幅|块)\s*", "", part.strip()))]


def has_local_plural_reference(message: str) -> bool:
    objects = local_creation_objects(message)
    # Only discharge plural references whose antecedents are explicitly in
    # this sentence. Mixed old/new targets still need historical resolution.
    quantified=bool(objects and re.match(r'^'+CREATION_COMMAND_PREFIX+r'\s*'
        r'(?:两|[二三四五六七八九十]|[2-9]\d*|1\d+)(?:个|条)'
        r'(?:独立|同心|完整|闭合|的)*(?:圆形|圆|矩形|线段|多边形)',message.strip()))
    return ((len(objects) >= 2 or quantified) and "它们" in message
            and not re.search(r"刚才|之前|上一|这个|那个|已有|原有|当前的", message))


def historical_reference_text(message: str) -> str:
    """Mask only singular references with one explicit local antecedent.

    Return text for reference detection, never rewrite the user's source.
    Historical and mixed-scope references remain available to memory lookup.
    """
    # The shared source view has already resolved sentence-local centre
    # relations. Mask only the pronoun in those proven spans; a separate
    # historical reference elsewhere in the message remains untouched.
    from .cad_circle_group_acceptance import circle_relation_source
    contract=circle_relation_source(message)
    if contract and local_creation_objects(message):
        for relation in contract['relations']:
            fragment=relation['evidence']['text']
            if fragment.startswith('它的'):
                message=message.replace(fragment,fragment.replace('它的','本句对象的',1))
    objects = local_creation_objects(message)
    if len(objects) != 1:
        return message
    name = objects[0]
    # Only an exact noun (not an arbitrary substring of a description) binds.
    if not re.fullmatch(r'[\w\u4e00-\u9fff]{1,24}', name):
        return message
    nouns = {name}
    if name == '圆形':
        nouns.add('圆')
    if name == '圆':
        nouns.add('圆形')
    # A reference has to occur after the creation declaration, separated by a
    # clause boundary. A historical qualifier still triggers normal lookup.
    cut = min((i for i, c in enumerate(message) if c in '，,。；;'), default=len(message))
    head, tail = message[:cut], message[cut:]
    tail = re.sub(r'这个(?:' + '|'.join(map(re.escape, sorted(nouns, key=len, reverse=True)))
                  + r')(?=$|[，,。；;\s]|的|放|移|改|不|并|且)', '本句对象', tail)
    return head + tail
