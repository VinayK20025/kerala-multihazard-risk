from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]

def test_yaml_configs_parse():
    for path in (ROOT / "config").glob("*.yaml"):
        with path.open(encoding="utf-8") as stream:
            assert yaml.safe_load(stream) is not None

def test_required_hazards_present():
    with (ROOT / "config/hazard_definitions.yaml").open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    assert set(config["hazards"]) == {
        "flood", "landslide", "drought", "coastal_erosion", "cyclone", "wildfire"
    }
