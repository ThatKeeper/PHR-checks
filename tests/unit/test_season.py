"""Fechas de la decoración de temporada (app/static/js/core/season.js), ejecutadas con Node si está instalado."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

SEASON = Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "core" / "season.js"
EXPECTED = {
    "2026-12-19": None, "2026-12-20": "navidad", "2026-12-30": "navidad", "2026-12-31": "ano-nuevo", "2027-01-01": "ano-nuevo", "2027-01-02": None,
    "2027-01-06": "reyes", "2027-01-26": "duarte", "2027-02-14": "amor", "2027-02-27": "independencia", "2027-02-28": None,
    "2026-05-24": None, "2026-05-31": "madres", "2027-05-30": "madres", "2026-07-26": "padres", "2026-07-19": None, "2027-08-16": "restauracion", "2027-11-06": "constitucion",
}


@pytest.mark.skipif(not shutil.which("node"), reason="requiere Node")
def test_each_date_has_its_season():
    script = SEASON.read_text(encoding="utf-8") + f"""
const out = {{}};
for (const d of {json.dumps(list(EXPECTED))}) {{ const [y, m, n] = d.split('-').map(Number); out[d] = currentSeason(new Date(y, m - 1, n, 12), ''); }}
console.log(JSON.stringify(out));"""
    done = subprocess.run(["node", "--input-type=module"], input=script, capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert {d: s and s["id"] for d, s in out.items()} == EXPECTED
    # Nochevieja y Año Nuevo son la misma fiesta: quien la quita el 31 no la ve volver el día 1
    assert out["2026-12-31"]["key"] == out["2027-01-01"]["key"] == "ano-nuevo-2027" and "2027" in out["2026-12-31"]["wish"]
