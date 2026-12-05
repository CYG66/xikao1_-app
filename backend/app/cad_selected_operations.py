"""Generic selected-geometry transforms, independent of template instances."""
from copy import deepcopy
import math


def offset_geometries(selected, distance, side):
    """Produce an equidistant copy; identity allocation belongs to the caller."""
    if (not isinstance(distance, (int, float)) or not math.isfinite(distance)
            or distance <= 0 or side not in {'inside', 'outside'}):
        return None, '请明确向内或向外偏移及有限正距离。'
    from shapely.geometry import Polygon, LineString, Point
    from shapely.ops import polygonize
    items = deepcopy(selected)
    amount = float(distance) * (-1 if side == 'inside' else 1)
    if items and all(g['type'] == 'line' for g in items):
        polygons = list(polygonize([LineString([(g['start']['x'], g['start']['y']),
                                              (g['end']['x'], g['end']['y'])]) for g in items]))
        if polygons:
            if len(polygons) != 1 or len(polygons[0].exterior.coords)-1 != len(items):
                return None, '偏移选区必须是单一完整闭合边界。'
            buffered = polygons[0].buffer(amount, join_style='mitre')
            if buffered.is_empty or buffered.geom_type != 'Polygon' or buffered.interiors:
                return None, '偏移导致空图形、分裂或孔洞，未保存。'
            coords = list(buffered.exterior.coords)
            edges = list(zip(coords, coords[1:]))
            if len(edges) != len(items):
                return None, '偏移改变边界拓扑，无法保留逐边身份，未保存。'
            for g in items:
                start, end = g['start'], g['end']
                vx, vy = end['x']-start['x'], end['y']-start['y']
                mid = Point((start['x']+end['x'])/2, (start['y']+end['y'])/2)
                parallel = [e for e in edges if abs(vx*(e[1][1]-e[0][1])-vy*(e[1][0]-e[0][0]))
                            <= 1e-7 * math.hypot(vx,vy) * math.dist(*e)]
                if not parallel:
                    return None, '偏移后无法对应原边界，未保存。'
                edge = min(parallel, key=lambda e: mid.distance(LineString(e)))
                edges.remove(edge)
                if vx*(edge[1][0]-edge[0][0])+vy*(edge[1][1]-edge[0][1]) < 0:
                    edge = edge[::-1]
                g['start'] = {**start, 'x': edge[0][0], 'y': edge[0][1]}
                g['end'] = {**end, 'x': edge[1][0], 'y': edge[1][1]}
            return items, None
    for g in items:
        if g['type'] in {'circle', 'arc'}:
            g['radius'] += amount
            if not math.isfinite(g['radius']) or g['radius'] <= 0:
                return None, '向内偏移超过圆形半径。'
        elif g['type'] == 'line':
            start, end = g['start'], g['end']
            dx, dy = end['x']-start['x'], end['y']-start['y']
            length = math.hypot(dx,dy)
            if not math.isfinite(length) or length <= 1e-9:
                return None, '线段长度无效。'
            for p in (start,end):
                p['x'] -= amount*dy/length
                p['y'] += amount*dx/length
        elif g['type'] == 'polyline' and g.get('closed'):
            if any(p.get('bulge') for p in g['vertices']):
                return None, '含圆弧凸度的多段线尚不支持直边偏移。'
            poly = Polygon([(p['x'],p['y']) for p in g['vertices']])
            if not poly.is_valid:
                return None, '原边界无效，未保存。'
            poly = poly.buffer(amount, join_style='mitre')
            if poly.is_empty or poly.geom_type != 'Polygon' or poly.interiors:
                return None, '偏移导致空图形、分裂或孔洞，未保存。'
            g['vertices'] = [{'x':x,'y':y,'z':0.0} for x,y in list(poly.exterior.coords)[:-1]]
        else:
            return None, '此图元尚不支持经过独立校验的等距偏移。'
    return items, None


def apply_selected_operation(geometries,selected,edit, *, reject_duplicate_overlap=False):
    from .incremental_cad import _bounds,_translate,_rotate,_mirror_transform,_geometry_signature
    selected=sorted(selected,key=lambda g:g['id'])
    operation=edit['operation'];b=_bounds(selected)
    if b is None:return None,'无法计算选区边界。'
    cx,cy=(b[0]+b[2])/2,(b[1]+b[3])/2
    batches=[]
    if operation=='duplicate':
        direction=edit.get('direction');distance=edit.get('distance_mm')
        if direction not in {'左','右','上','下'} or not isinstance(distance,(int,float)) or not math.isfinite(distance) or distance<=0:
            return None,'请明确复制方向和正的距离。'
        size=b[2]-b[0] if direction in {'左','右'} else b[3]-b[1]
        distance+=size if edit.get('placement')=='gap' else 0
        if reject_duplicate_overlap and distance < size - 1e-6:
            return None,'复制位置与原图形重叠，请增大位移或指定间距。'
        items=deepcopy(selected)
        _translate(items,(-distance if direction=='左' else distance) if direction in {'左','右'} else 0,
            (-distance if direction=='下' else distance) if direction in {'上','下'} else 0)
        batches=[items]
    elif operation=='array':
        if edit.get('array_mode')=='rectangular':
            rows,columns=edit.get('rows'),edit.get('columns');dy,dx=edit.get('row_spacing_mm'),edit.get('column_spacing_mm')
            if not all(type(v) is int and v>0 for v in (rows,columns)) or not all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in (dx,dy)):
                return None,'请补充阵列行列数以及正的行列间距。'
            if rows*columns>50:return None,'阵列数量不能超过50。'
            for row in range(rows):
                for col in range(columns):
                    if row==col==0:continue
                    items=deepcopy(selected);_translate(items,col*dx,row*dy);batches.append(items)
        elif edit.get('array_mode')=='polar':
            count=edit.get('count')
            if type(count) is not int or not 2<=count<=50:return None,'请补充2到50之间的环形阵列数量。'
            angle=edit.get('angle_degrees',360/count)
            if type(angle) not in (int,float) or not math.isfinite(angle) or abs(angle)<1e-9:
                return None,'环形阵列需要有限非零的每份间隔角度。'
            edit['angle_degrees']=angle
            for i in range(1,count):
                items=deepcopy(selected);_rotate(items,edit['angle_degrees']*i,cx,cy);batches.append(items)
        else:
            return None,'请明确矩形阵列或环形阵列。'
    elif operation=='mirror':
        axis=edit.get('mirror_axis')
        if axis not in {'vertical','horizontal'}:return None,'请明确镜像方向（左右或上下）。'
        coordinate=edit.get('mirror_coordinate_mm')
        if coordinate is not None and (not isinstance(coordinate,(int,float)) or not math.isfinite(coordinate)):
            return None,'镜像轴坐标必须是有限数值。'
        items=deepcopy(selected);_mirror_transform(items,axis,coordinate)
        if edit.get('keep_source',True) is False:
            replacements={g['id']:g for g in items}
            return [replacements.get(g['id'],g) for g in geometries],None
        signatures={_geometry_signature(g) for g in selected}
        if all(_geometry_signature(g) in signatures for g in items):
            return None,'该图形在此轴上完全对称，镜像结果与原图重合，请明确镜像轴的位置或副本的位移。'
        # Mirroring in the selected bounding-box axis may overlap the source;
        # never invent an additional translation that the user did not specify.
        batches=[items]
    elif operation=='offset':
        from shapely.errors import GEOSException
        try:
            items,error=offset_geometries(selected,edit.get('distance_mm'),edit.get('offset_side'))
        except (ValueError, ArithmeticError, GEOSException):
            return None,'偏移几何计算失败，未生成副本或保存。'
        if items is None:return None,error
        batches=[items]
    else:return None,'不支持该选区操作。'
    if sum(map(len,batches))>100:return None,'新增图元超过单次修改预算100。'
    next_id=max(g['id'] for g in geometries)+1;created=[]
    for batch_index, batch in enumerate(batches):
        for g in batch:
            if operation in {'duplicate','mirror','offset','array'}:
                # Capture provenance before replacing the copied source ID.
                # The outer executor consumes this transient marker into the
                # existing execution_identity proof and removes it from geometry.
                g['_cad_source_id'] = g['id']
                if operation == 'array':
                    g['_cad_copy_index'] = batch_index
            g['id']=next_id;created.append(next_id);next_id+=1
    edit['created_geometry_ids']=created
    return geometries+[g for batch in batches for g in batch],None
