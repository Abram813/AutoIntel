import numpy as np
import pytest
from autointel.config import FEATURES
from autointel.model import split_data,metrics,radius_for,score_deal,estimate,calibrate,interval_radius

def test_split_separation(prepared):
    df,_=prepared
    parts=list(split_data(df).values())
    assert sum(map(len,parts))==len(df)
    for a,b in zip(parts,parts[1:]):
        assert a.posted_at.max()[:10]<b.posted_at.min()[:10]
        assert set(a.id).isdisjoint(b.id)

def test_split_rejects_insufficient_dates(prepared):
    with pytest.raises(ValueError,match="eight"):
        split_data(prepared[0].head(20))

def test_model_comparison_and_holdout_only(prepared,evaluated):
    artifact,report,valuations=evaluated
    assert len(report["validation"])==4
    assert report["selected_model"]==min(report["validation"],key=lambda m:report["validation"][m]["mae"])
    assert set(valuations.id)==set(split_data(prepared[0])["test"].id)
    assert (valuations.low<=valuations.estimate).all()
    assert (valuations.high>=valuations.estimate).all()
    assert valuations.deal_score.dropna().between(0,100).all()
    assert report["test"]["n"]==len(valuations)
    assert 0<=report["interval"]["observed_test_coverage"]<=1
    assert artifact["reference"]["mileage"]>0

def test_deal_uncertainty_and_bounds():
    assert score_deal(8000,10000,1000)["deal_category"]=="Potentially undervalued"
    assert score_deal(12000,10000,1000)["deal_category"]=="Potentially overpriced"
    assert score_deal(9500,10000,2000)["deal_category"]=="Within estimate range"
    assert score_deal(9500,10000,2000)["deal_score"]<score_deal(9500,10000,500)["deal_score"]
    assert score_deal(10000,10000,2000)["deal_score"]==50
    assert score_deal(500,1000,2000)["low"]==0

def test_calibration_uses_predicted_price_and_fallback():
    predicted=np.array([5000.0]*120+[30000.0]*120+[50000.0]*10)
    actual=predicted+np.array([100.0]*120+[3000.0]*120+[5000.0]*10)
    global_radius,bands=calibrate(actual,predicted)
    assert bands["Under $10k"]["radius_usd"]==100
    assert bands["$20k–$40k"]["radius_usd"]==3000
    assert bands["$40k+"]["global_fallback"]
    assert interval_radius({"interval_bands":bands,"radius":global_radius},30000)==3000
    assert radius_for(np.arange(10))==9
    with pytest.raises(ValueError):radius_for(np.arange(2))

def test_predict_unknown_and_ref_factors(prepared,evaluated):
    row=prepared[0].iloc[0][FEATURES].to_dict()
    row["make"]="unseen";row["model"]="unseen";row["year"]=2028
    result=estimate(evaluated[0],row,asking=12000)
    assert len(result["factors"])==4
    assert len(result["warnings"])>=2
    assert result["low"]<=result["estimate"]<=result["high"]
    assert "deal_score" in result


def test_extreme_price_anomaly_suppresses_score():
    result=score_deal(500,16000,5000)
    assert result["deal_score"] is None and "anomaly" in result["deal_category"]
    assert score_deal(30000,8000,3000)["deal_score"] is None
