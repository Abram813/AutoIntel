from pathlib import Path
from autointel.pipeline import run
from autointel.db import Database
from scripts.snapshot import pack,restore
import pytest

def test_pipeline_package_round_trip(fixture_raw,tmp_path,monkeypatch):
    monkeypatch.delenv("DATABASE_URL",raising=False)
    source=tmp_path/"fixture.csv";fixture_raw.to_csv(source,index=False)
    output=tmp_path/"processed"
    quality,report=run(source,output,1000)
    assert quality["clean_rows"]==320
    assert quality["holdout_valuations"]==report["test"]["n"]
    assert Database(output/"market.sqlite",url="").get_meta()["quality"]["clean_rows"]==320
    archive=tmp_path/"snapshot.tar.gz";manifest=tmp_path/"manifest.json"
    pack(output,archive,manifest)
    restored=tmp_path/"restored"
    restore(archive,manifest,restored)
    assert Database(restored/"market.sqlite",url="").listings({})["total"]==320
    with archive.open("ab") as f:f.write(b"tampered")
    with pytest.raises(ValueError,match="checksum"):
        restore(archive,manifest,tmp_path/"tampered")
