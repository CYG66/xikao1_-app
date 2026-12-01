from copy import deepcopy
import json
import pytest
from app.agent_skills import layer_drawing_paths
from app.drawing_store import preview_paths
from app.drawing_versions import DrawingVersionStore
from app.incremental_cad import edit_candidate_geometries


@pytest.mark.parametrize('role,semantic,expected',[
    ('annotation','AUXILIARY','annotation'),
    ('reference','AUXILIARY','reference'),
    ('printing','SKIP','ignored'),
    ('reference','DRAW','printing'),
    ('printing','TRAVEL','reference'),
    ('ignored','AUXILIARY','ignored'),
    ('printing','IGNORE','ignored'),
    ('printing','ANNOTATION','annotation'),
])
def test_compatible_entity_identity_survives_layer_defaults(role,semantic,expected):
    source=[{'id':1,'type':'line','template_instance':1,'start':{'x':0,'y':0},'end':{'x':1000,'y':0},
             'role':role,'path_semantic':semantic}]
    before=deepcopy(source)
    payload=layer_drawing_paths(source)
    assert payload['lines'][0]['role']==expected
    assert payload['lines'][0]['path_semantic']=={'IGNORE':'SKIP','ANNOTATION':'AUXILIARY'}.get(semantic,semantic)
    assert source==before
    assert bool(preview_paths(payload))==(expected=='printing')
    edit={'operation':'translate','dx_mm':100,'dy_mm':0,
          'selector':{'kind':'attribute','attribute':'semantic','value':expected}}
    result,error=edit_candidate_geometries(source,edit)
    assert error is None,error
    assert result[0]['start']['x']==100


def test_annotation_identity_and_nonprinting_admission_survive_real_save_reload(tmp_path):
    source=[{'id':i,'type':'line','template_instance':i,'start':{'x':i*1000,'y':0},
             'end':{'x':i*1000+100,'y':0},'role':role,'path_semantic':semantic}
            for i,role,semantic in [(1,'annotation','AUXILIARY'),(2,'reference','AUXILIARY'),(3,'printing','DRAW')]]
    payload=layer_drawing_paths(source)
    store=DrawingVersionStore(tmp_path/'versions.json')
    saved=store.save(tmp_path/'drawings','roles',payload,'test')
    reloaded=json.loads((tmp_path/'drawings'/saved['file_name']).read_text(encoding='utf-8'))
    assert reloaded==payload
    assert len(preview_paths(reloaded))==1
    assert reloaded['layers'][0]['role']=='reference'  # Conservative shared layer default.
    edit={'operation':'translate','dx_mm':100,'dy_mm':0,
          'selector':{'kind':'attribute','attribute':'semantic','value':'annotation'}}
    result,error=edit_candidate_geometries(reloaded['lines'],edit)
    assert error is None,error
    assert [g['id'] for g,old in zip(result,reloaded['lines']) if g!=old]==[1]
