from types import SimpleNamespace
from occupancy import location_utilization, warehouse_occupancy

def loc(id,capacity,blocked=False):return SimpleNamespace(id=id,capacity=capacity,blocked=blocked)

def test_five_states():
    assert location_utilization(loc(1,10),0)['state']=='empty'
    assert location_utilization(loc(1,10),5)['state']=='free'
    assert location_utilization(loc(1,4),3)['state']=='almost'
    assert location_utilization(loc(1,4),4)['state']=='full'
    assert location_utilization(loc(1,4,True),0)['state']=='blocked'

def test_percent_threshold_and_overfull():
    assert location_utilization(loc(1,4),3)['percent']==75
    assert location_utilization(loc(1,4),6)['percent']==100
    assert location_utilization(loc(1,4),6)['free_slots']==0
    assert location_utilization(loc(1,0),0)['state']=='full'

def test_warehouse_summary():
    ls=[loc(1,4),loc(2,4),loc(3,4,True)]
    result, totals=warehouse_occupancy(ls,{1:0,2:4,3:1})
    assert totals=={'empty':1,'free':0,'almost':0,'full':1,'blocked':1,'total':3}
    assert result[3]['percent']==25
