"""Deterministic tests: no real model or network required."""
from pathlib import Path
import tempfile, sys, json, zipfile, io, os
from packet_codec import *
from forge_core import Project,autonomous,export_project,import_zip
def run():
    for raw in (b"",b"plain",b"  tabs\t | \\  \r\n\r\nlast",b"\xef\xbb\xbfabc\n",b"\xff\xfe"+"hello\r\nworld".encode("utf-16le"),b"\xfe\xff"+"\u2603\r\n\n".encode("utf-16be"),b"\n",b"one\r\ntwo\nthree\rfour",b"\x89PNG\r\n\x1a\n\x00\xff",bytes(range(256))):
        p=classify("fixture",raw);assert restore(decode(encode(p)))==raw,(raw,p)
    x=make("table",["name","value"],[[" a | b ",None],["slash\\",True],["",0],["line\n",False]])
    assert decode(encode(x))==x
    p=text_to_packet("code.py",b"  a\r\nb\nc");r=apply_edits(p,[{"line":2,"text":"new"},{"line":3,"op":"insert_before","text":"extra"}]);assert packet_to_text(r)==b"  a\r\nnew\nextra\nc"
    b=binary_to_packet("x",bytes(range(256))*500);b["rows"][0][3]="AAAA"
    try:packet_to_binary(b)
    except ValueError:pass
    else:raise AssertionError("Bad blob accepted")
    data=io.BytesIO()
    with zipfile.ZipFile(data,"w") as z:z.writestr("a.txt",b"  x\r\n");z.writestr("b.bin",b"\x00\xff")
    manifest,entries=zip_to_packets("x.zip",data.getvalue())
    with zipfile.ZipFile(io.BytesIO(packets_to_zip(manifest,entries))) as z:assert z.read("a.txt")==b"  x\r\n" and z.read("b.bin")==b"\x00\xff"
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)/"project";root.mkdir();src=root/"broken.py";original=b"def f():\r\n    return (\r\n";src.write_bytes(original)
        proj=Project(root)
        steps=iter([{"action":"read","path":"broken.py"},{"action":"edit","path":"broken.py","sha256":sha(original),"edits":[{"line":2,"text":"    return 3"}]},{"action":"write","path":"test_value.py","text":"from broken import f\nassert f()==3\n"},{"action":"run","argv":["python","test_value.py"]},{"action":"verify","build":False},{"action":"finish","status":"done","message":"test and syntax check passed"}])
        def fake(settings,msgs):return json.dumps(next(steps))
        result=autonomous(proj,"Fix syntax and add verification",{"context":8192},model=fake)
        assert result["status"]=="done",result
        assert src.read_bytes()==b"def f():\r\n    return 3\r\n"
        assert (root/"test_value.py").is_file()
        package=export_project(root,Path(d)/"project.zip");out=import_zip(package,Path(d)/"extracted");assert (out/"broken.py").read_bytes()==src.read_bytes()
        assert proj.rollback()["restored"]==2
        assert src.read_bytes()==original and not (root/"test_value.py").exists()
    print("PASS: byte-exact text/binary packet round trips, typed cells, checksum rejection, ZIP entry round-trip, targeted edits, agent orchestration (scripted model), real Python command, static verification, export/import, rollback.")
if __name__=="__main__":run()
