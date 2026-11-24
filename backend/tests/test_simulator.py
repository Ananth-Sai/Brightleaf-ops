import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from simulator.sim import HubSimulator  # noqa: E402

DATA_DIR = ROOT_DIR.parent / "data_package-20261123T103445Z-1-001" / "data_package"


def test_simulator_replay_order_and_emit(tmp_path: Path) -> None:
    sim = HubSimulator(source_dir=DATA_DIR, live_dir=tmp_path / "live_hub")
    ordered = sim.get_ordered_source_files()
    assert len(ordered) > 100
    assert ordered[0].name.startswith("PRICELIST_")

    count = sim.run_loop(days_per_minute=0, max_files=4)
    assert count == 4
    assert len(list(sim.outbox_dir.iterdir())) == 4


def test_simulator_re_emit_and_damaged(tmp_path: Path) -> None:
    sim = HubSimulator(source_dir=DATA_DIR, live_dir=tmp_path / "live_hub")
    sim.run_loop(days_per_minute=0, max_files=3)

    dup_path = sim.re_emit_file("TLOG_BL01_000001.xml", as_copy=True)
    assert dup_path.exists()
    assert dup_path.name == "DUP_TLOG_BL01_000001.xml"

    dam_path = sim.emit_damaged_file(store="BL01")
    assert dam_path.exists()
    assert "TRUNCATED_CORRUPT_XML" in dam_path.read_text(encoding="utf-8")


def test_simulator_inbox_ignores_tmp_and_processes_valid_change(tmp_path: Path) -> None:
    sim = HubSimulator(source_dir=DATA_DIR, live_dir=tmp_path / "live_hub")

    # .tmp file must be ignored
    tmp_file = sim.inbox_dir / "CHG-20261020-0001.xml.tmp"
    tmp_file.write_text("<ChangeFile/>", encoding="utf-8")
    assert sim.process_inbox() == []
    assert tmp_file.exists()

    # Valid update + add + deactivate
    valid_xml = """<?xml version="1.0" encoding="UTF-8"?>
<ChangeFile changeId="CHG-20261020-0001" storeId="BL01" created="2026-10-20 06:15:00">
  <Items>
    <Item action="update" code="200000001025" variant="000" price="4.65"/>
    <Item action="add" code="085612000778" variant="000" description="Ginger Beer 12oz"
          dept="11" price="2.29" taxGroup="T1" minAge="0" unit="EA" containers="1"/>
    <Item action="deactivate" code="200000001032" variant="000"/>
  </Items>
</ChangeFile>"""
    final_file = sim.inbox_dir / "CHG-20261020-0001.xml"
    tmp_file.write_text(valid_xml, encoding="utf-8")
    tmp_file.rename(final_file)

    results = sim.process_inbox()
    assert len(results) == 1
    ack_path = results[0]
    assert ack_path.name == "ACK_BL01_CHG-20261020-0001.xml"

    root = ET.fromstring(ack_path.read_text(encoding="utf-8"))
    assert root.get("result") == "APPLIED"
    assert len(root.findall("ItemResult")) == 3
    assert sim.catalogs["BL01"]["items"][("200000001025", "000")]["price"] == "4.65"
    assert ("085612000778", "000") in sim.catalogs["BL01"]["items"]
    assert sim.catalogs["BL01"]["items"][("200000001032", "000")]["active"] == "N"
    assert (sim.processed_dir / "CHG-20261020-0001.xml").exists()

    # Re-sending the same changeId produces ALREADY_APPLIED
    final_file.write_text(valid_xml, encoding="utf-8")
    dup_res = sim.process_inbox()
    dup_root = ET.fromstring(dup_res[0].read_text(encoding="utf-8"))
    assert dup_root.get("result") == "ALREADY_APPLIED"


def test_simulator_inbox_validation_errors(tmp_path: Path) -> None:
    sim = HubSimulator(source_dir=DATA_DIR, live_dir=tmp_path / "live_hub")

    # Partial failure: E312 (missing variant), E315 (>24 char desc), E318 (bad price), plus 1 valid
    partial_xml = """<?xml version="1.0" encoding="UTF-8"?>
<ChangeFile changeId="CHG-20261020-0002" storeId="BL01" created="2026-10-20 06:20:00">
  <Items>
    <Item action="update" code="200000001025" variant="" price="4.50"/>
    <Item action="update" code="200000001025" variant="000"
          description="This description is way over twenty four chars" price="4.50"/>
    <Item action="update" code="200000001025" variant="000" price="1000.00"/>
    <Item action="update" code="200000001025" variant="000" price="4.55"/>
  </Items>
</ChangeFile>"""
    (sim.inbox_dir / "CHG-20261020-0002.xml").write_text(partial_xml, encoding="utf-8")
    ack_path = sim.process_inbox()[0]
    root = ET.fromstring(ack_path.read_text(encoding="utf-8"))
    assert root.get("result") == "PARTIAL"
    codes = [el.get("errorCode") for el in root.findall("ItemResult")]
    assert codes == ["E312", "E315", "E318", None]

    # Whole-file rejection E410 (Account maintenance forbidden)
    e410_xml = """<?xml version="1.0" encoding="UTF-8"?>
<ChangeFile changeId="CHG-20261020-0003" storeId="BL01" created="2026-10-20 06:25:00">
  <Accounts>
    <Account id="BA-0001" creditLimit="900.00"/>
  </Accounts>
</ChangeFile>"""
    (sim.inbox_dir / "CHG-20261020-0003.xml").write_text(e410_xml, encoding="utf-8")
    rej_path = sim.process_inbox()[0]
    assert rej_path.name == "REJ_BL01_CHG-20261020-0003.xml"
    rej_root = ET.fromstring(rej_path.read_text(encoding="utf-8"))
    assert rej_root.get("errorCode") == "E410"
