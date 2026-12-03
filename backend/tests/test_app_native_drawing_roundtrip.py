from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.schemas import DrawingSaveRequest
from app.drawing_versions import DrawingVersionStore
from app.routers import drawings


@pytest.fixture
def native_store(monkeypatch,tmp_path):
    store=DrawingVersionStore(tmp_path/'versions.json');cad=tmp_path/'cad'
    monkeypatch.setattr(drawings,'_cad_directory',lambda:cad)
    monkeypatch.setattr(drawings,'drawing_versions',store)
    monkeypatch.setattr(drawings,'resolve_drawing',lambda name:cad/name if (cad/name).exists() else None)
    return store


def test_native_load_save_preserves_spline_weights_knots_layers_and_ellipse(native_store):
    gs=[{'id':7,'type':'spline','layer_id':3,'degree':2,'role':'printing',
         'control_points':[{'x':0,'y':0},{'x':1000,'y':2000},{'x':2000,'y':0}],
         'weights':[1,2,1],'knots':[0,0,0,1,1,1],'closed':False},
        {'id':11,'type':'ellipse','layer_id':4,'center':{'x':4000,'y':0},'major_axis':{'x':700,'y':0},'ratio':.5}]
    before=deepcopy(gs)
    result=drawings.save_drawing(DrawingSaveRequest(name='native',geometries=gs))
    assert result['ok'],result
    loaded=drawings.drawing_preview(result['file_name'])
    assert loaded['geometries']==before
    assert {p['geometry_id'] for p in loaded['geometry_paths']}=={7,11}
    assert len(loaded['geometry_paths'][0]['points'])>3
    second=drawings.save_drawing(DrawingSaveRequest(name='native',geometries=loaded['geometries'],overwrite=True,file_name=result['file_name']))
    assert second['ok'] and second['file_name']!=result['file_name']
    assert native_store.payload(result['file_name'])['lines']==before
    assert native_store.payload(second['file_name'])['lines']==before
    import io, ezdxf
    response=drawings.export_drawing_dxf(second['file_name'])
    assert response.status_code==200
    document=ezdxf.read(io.StringIO(response.body.decode('utf-8')))
    types=[e.dxftype() for e in document.modelspace()]
    assert types.count('SPLINE')==1 and types.count('ELLIPSE')==1


def test_legacy_segments_remain_supported(native_store):
    assert drawings.save_drawing(DrawingSaveRequest(name='legacy',segments=[{'start_x':0,'start_y':0,'end_x':1,'end_y':0}]))['ok']


def test_bad_native_or_duplicate_ids_are_not_saved(native_store):
    g={'id':1,'type':'circle','layer_id':1,'center':{'x':0,'y':0},'radius':100}
    assert not drawings.save_drawing(DrawingSaveRequest(name='bad',geometries=[g,g]))['ok']
    assert not drawings.save_drawing(DrawingSaveRequest(name='bad',geometries=[{**g,'radius':-1}]))['ok']
    with pytest.raises(ValidationError):DrawingSaveRequest(name='empty')
