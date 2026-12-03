import ast
import re
from pathlib import Path

import app.models  # noqa: F401 - register every model on Base.metadata
from app.database import Base


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPOSITORY_ROOT / "db" / "init" / "01-schema.sql"
SEED_PATH = REPOSITORY_ROOT / "db" / "init" / "02-seed.sql"
COMPOSE_PATH = REPOSITORY_ROOT / "docker-compose.yml"
SIMULATOR_PATH = REPOSITORY_ROOT / "simulator" / "noise.py"

EXPECTED_FOREIGN_KEYS = {
    ("devices", "location_id"): "locations.id",
    ("readings", "device_id"): "devices.id",
    ("alert_rules", "device_id"): "devices.id",
    ("events", "device_id"): "devices.id",
    ("events", "alert_rule_id"): "alert_rules.id",
}


def _read_required(path: Path) -> str:
    assert path.is_file(), (
        "required B2.2 file is missing: "
        f"{path.relative_to(REPOSITORY_ROOT)}"
    )
    return path.read_text(encoding="utf-8")


def _simulator_locations() -> list[tuple[str, float, float]]:
    tree = ast.parse(_read_required(SIMULATOR_PATH))
    assignment = next(
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "SENSORS" for target in node.targets)
    )
    return [
        (row[0], float(row[1]), float(row[2]))
        for row in ast.literal_eval(assignment.value)
    ]


def test_postgres_init_schema_covers_every_sqlalchemy_model_table():
    sql = _read_required(SCHEMA_PATH)
    for table_name in Base.metadata.tables:
        assert re.search(
            rf"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+{re.escape(table_name)}\s*\(",
            sql,
            re.IGNORECASE,
        ), f"init SQL does not create model table {table_name}"


def test_model_and_postgres_init_use_restrictive_foreign_keys():
    sql = _read_required(SCHEMA_PATH)
    for (table_name, column_name), target in EXPECTED_FOREIGN_KEYS.items():
        foreign_keys = list(Base.metadata.tables[table_name].c[column_name].foreign_keys)
        assert len(foreign_keys) == 1
        assert foreign_keys[0].target_fullname == target
        assert foreign_keys[0].ondelete == "RESTRICT"
        target_table, target_column = target.split(".")
        pattern = (
            rf"FOREIGN\s+KEY\s*\(\s*{re.escape(column_name)}\s*\)\s*"
            rf"REFERENCES\s+{re.escape(target_table)}\s*"
            rf"\(\s*{re.escape(target_column)}\s*\)\s+ON\s+DELETE\s+RESTRICT"
        )
        assert re.search(pattern, sql, re.IGNORECASE), (
            f"{table_name}.{column_name} must reference {target} with ON DELETE RESTRICT"
        )


def test_postgres_init_creates_every_declared_model_index():
    sql = _read_required(SCHEMA_PATH)
    for table in Base.metadata.tables.values():
        for index in table.indexes:
            assert re.search(
                rf"CREATE\s+INDEX\s+IF\s+NOT\s+EXISTS\s+{re.escape(index.name)}\b",
                sql,
                re.IGNORECASE,
            ), f"init SQL is missing model index {index.name}"


def test_seed_locations_match_all_simulator_locations_and_coordinates():
    sql = _read_required(SEED_PATH)
    match = re.search(
        r"FROM\s*\(\s*VALUES(?P<rows>.*?)\)\s+AS\s+seeded\s*\(",
        sql,
        re.IGNORECASE | re.DOTALL,
    )
    assert match, "seed must declare its locations as a VALUES table"
    rows = re.findall(
        r"\(\s*'((?:''|[^'])*)'\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)",
        match.group("rows"),
    )
    actual = [(name.replace("''", "'"), float(lat), float(lon)) for name, lat, lon in rows]
    expected = _simulator_locations()
    assert actual == expected
    assert len({name.casefold() for name, _, _ in actual}) == len(actual)


def test_seed_contains_only_the_global_demo_threshold_rule_and_no_devices():
    sql = _read_required(SEED_PATH)
    assert re.search(
        r"INSERT\s+INTO\s+alert_rules\s*\(\s*name\s*,\s*device_id\s*,\s*"
        r"threshold_db\s*,\s*min_duration_seconds\s*,\s*enabled\s*\)\s*"
        r"SELECT\s+'Demo threshold 70/10'\s*,\s*NULL\s*,\s*70(?:\.0+)?\s*,\s*10\s*,\s*TRUE",
        sql,
        re.IGNORECASE | re.DOTALL,
    )
    assert not re.search(r"INSERT\s+INTO\s+devices\b", sql, re.IGNORECASE)


def test_compose_mounts_init_sql_read_only_for_the_postgres_entrypoint():
    compose = _read_required(COMPOSE_PATH)
    assert "./db/init:/docker-entrypoint-initdb.d:ro" in compose
