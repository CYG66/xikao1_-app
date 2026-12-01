from copy import deepcopy
import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract
from app.logical_topology import evolve_logical_graph_for_edit
from tests.test_mirror_offset_array_constraint import _rectangle
from tests.test_shared_offset_execution import bounds


@pytest.mark.parametrize('operation,params',[
    ('duplicate',{'direction':'右','distance_mm':4000,'placement':'offset'}),
    ('mirror',{'mirror_axis':'vertical','mirror_coordinate_mm':5000,'keep_source':True}),
    ('offset',{'offset_side':'outside','distance_mm':200}),
    ('array',{'array_mode':'rectangular','rows':2,'columns':3,'row_spacing_mm':2000,'column_spacing_mm':3000}),
    ('array',{'array_mode':'polar','count':2,'angle_degrees':90}),
])
def test_copy_operations_share_object_identity_refs_bounds_and_replay(operation,params):
    source=list(reversed(_rectangle(1,0,0)))
    objects=[{'object_id':'frame','object_type':'rectangle','label':'矩形','confirmed':True,
        'identity_key':'frame','assembly_id':'assembly','assembly_label':'组件',
        'geometry_refs':[11,12,13,14], 'metadata':{'keep':['evidence']},
        'bounds':{'min_x':0,'min_y':0,'max_x':2000,'max_y':1000}}]
    original=deepcopy((source,objects))
    edit={'operation':operation,'geometry_ids':[14,13,12,11],**params}
    target,error=edit_candidate_geometries(source,edit)
    assert error is None,error
    contract=build_cad_edit_contract(edit)
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert updated[0]==objects[0] and (source,objects)==original
    assert len(updated)==1+len(edit['created_geometry_ids'])//4
    assert len({o['object_id'] for o in updated})==len(updated)
    for obj in updated[1:]:
        assert obj['derived_from_object_id']=='frame'
        assert obj['identity_key']==obj['object_id']
        assert obj['metadata']=={'keep':['evidence']}
        assert set(obj['geometry_refs'])<=set(edit['created_geometry_ids'])
        copied=[g for g in target if g['id'] in obj['geometry_refs']]
        x0,y0,x1,y1=bounds(copied)
        assert obj['bounds']==pytest.approx({'min_x':x0,'min_y':y0,'max_x':x1,'max_y':y1})
    replay=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert replay==(updated,graph)
    updated[-1]['metadata']['keep'].append('mutation')
    assert objects==original[1]


def test_partial_object_is_not_fabricated_as_a_complete_clone():
    source=_rectangle(1,0,0)
    objects=[{'object_id':'frame','identity_key':'frame','geometry_refs':[11,12,13,14]}]
    edit={'operation':'duplicate','geometry_ids':[11],'direction':'右','distance_mm':4000,'placement':'offset'}
    target,error=edit_candidate_geometries(source,edit)
    assert error is None
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,{},build_cad_edit_contract(edit))
    assert updated==objects
