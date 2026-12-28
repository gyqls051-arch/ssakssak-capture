"""읽는 순간 다른 프로그램이 잡고 있던 설정 파일을 빈 값으로 덮어써 잃지 않는다."""
import json
from pathlib import Path

from ssakkimchi import safe_json


def test_a_file_that_could_not_be_read_is_kept_before_it_is_replaced(monkeypatch, tmp_path):
    path = tmp_path / "palette.json"
    path.write_text('{"palette": ["#112233"]}', encoding="utf-8")
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", lambda _self: (_ for _ in ()).throw(PermissionError("locked")))
        assert safe_json.read_json_dict(path) == {}
    safe_json.write_json(path, {"palette": []})
    assert json.loads(path.read_text(encoding="utf-8")) == {"palette": []}
    kept = tmp_path / "palette.json.bad"
    assert json.loads(kept.read_text(encoding="utf-8")) == {"palette": ["#112233"]}

    kept.unlink()
    safe_json.write_json(path, {"palette": ["#445566"]})
    assert not kept.exists()  # 한 번만 남긴다


def test_a_file_read_again_later_is_not_copied(monkeypatch, tmp_path):
    path = tmp_path / "palette.json"
    path.write_text("{}", encoding="utf-8")
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", lambda _self: (_ for _ in ()).throw(PermissionError("locked")))
        safe_json.read_json_dict(path)
    assert safe_json.read_json_dict(path) == {}
    safe_json.write_json(path, {"a": 1})
    assert not (tmp_path / "palette.json.bad").exists()
