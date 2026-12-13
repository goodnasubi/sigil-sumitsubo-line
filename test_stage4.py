#!/usr/bin/env python3
"""Sumitsubo 段4テスト（出所証明: マニフェストの作成・署名・検証）。

前提:
  - sigil が PATH にあるか環境変数 SIGIL で指定できること（段1チェッカ・判定器の build）。
  - build123d 入り Python は環境変数 SUMITSUBO_PYTHON、無ければ現在の Python。
  - forge-attest の実行ファイルを環境変数 FORGE_ATTEST で指定すること
    （goodnasubi/sigil-forge-attest を固定コミットで build したもの。CI 参照）。
  - 現在の Python に cryptography（requirements-test.txt で版固定）があること。

テスト用の鍵は forge-attest の試験（tools/cli_e2e.py）と同じ作法で、試験の中で
ラベルから決定的に導出し、0600 で一時フォルダに置く。リポジトリには鍵を置かない。
信頼束・失効一覧（policy-sign 鍵の署名つき）・ロック表・許可表も試験の中で作る。
"""
import base64
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

HERE = Path(__file__).resolve().parent
SIGIL = os.environ.get("SIGIL") or shutil.which("sigil")
BACKEND_PYTHON = os.environ.get("SUMITSUBO_PYTHON") or sys.executable
FORGE = os.environ.get("FORGE_ATTEST") or shutil.which("forge-attest")

N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
PREFIX = b"sigil-forge-attest-v1\n"
T0 = 1780000000
YEAR = 365 * 86400
COMMIT = "c" * 40
TIME = ["--time-lower", str(T0), "--time-upper", str(T0 + 1)]

failures = []


def check(name, cond, detail=""):
    if cond:
        print(f"ok: {name}")
    else:
        print(f"NG: {name} {detail}")
        failures.append(name)


def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


class Key:
    """forge-attest tools/cli_e2e.py と同じ導出（ラベルの SHA-256 から決定的に作る試験用の鍵）。"""

    def __init__(self, label, scope):
        self.d = int.from_bytes(hashlib.sha256(("sumitsubo-stage4-test-key:" + label).encode()).digest(), "big") % (N - 1) + 1
        self.priv = ec.derive_private_key(self.d, ec.SECP256R1())
        self.pub = self.priv.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.kid = hashlib.sha256(self.pub).hexdigest()[:32]
        self.scope = scope

    def raw(self):
        return self.d.to_bytes(32, "big")

    def sign(self, msg):
        return self.priv.sign(msg, ec.ECDSA(hashes.SHA256(), deterministic_signing=True)).hex()

    def entry(self):
        return {"key_id": self.kid, "public_key": self.pub.hex(), "scope": self.scope,
                "not_before": T0 - YEAR, "not_after": T0 + YEAR, "status": "active"}


def leak_needles(raw32):
    d = int.from_bytes(raw32, "big")
    return [raw32, raw32.hex().encode(), raw32.hex().upper().encode(),
            base64.b64encode(raw32), base64.urlsafe_b64encode(raw32), str(d).encode()]


def build(source, workdir):
    out = Path(workdir) / source.stem
    subprocess.run([SIGIL, "build", "--raw-argv", str(source), "main", "-o", str(out)],
                   check=True, capture_output=True, text=True, cwd=HERE)
    return str(out)


def run(argv, cwd):
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True)


def attest(*args, cwd):
    return run([sys.executable, str(HERE / "attest.py"), *args, "--forge-attest", FORGE]
               if args[0] in ("sign", "verify") else
               [sys.executable, str(HERE / "attest.py"), *args, "--python", BACKEND_PYTHON], cwd)


class Fixture:
    """鍵・信頼束・失効一覧・ロック表・許可表を置いた作業フォルダ。"""

    def __init__(self, root):
        self.root = Path(root)
        self.ci = Key("ci", "ci-build")
        self.pol = Key("policy", "policy-sign")
        self.stranger = Key("stranger", "ci-build")
        self.keys = self.root / "keys"
        self.keys.mkdir()
        for name, k in (("ci.key", self.ci), ("stranger.key", self.stranger), ("pol.key", self.pol)):
            p = self.keys / name
            p.write_bytes(k.raw())
            os.chmod(p, 0o600)
        self.secrets = [k.raw() for k in (self.ci, self.pol, self.stranger)]
        (self.keys / "bundle.json").write_bytes(
            canon({"version": "v1", "keys": [self.ci.entry(), self.pol.entry()]}))
        payload = {"revocations": []}
        (self.keys / "revs.json").write_bytes(canon({
            "version": "v1", "alg": "ecdsa-p256-sha256", "key_id": self.pol.kid,
            "payload": payload, "signature": self.pol.sign(PREFIX + canon(payload))}))
        (self.keys / "lock.json").write_bytes(canon({"version": "v1", "entries": []}))
        (self.keys / "allow.json").write_bytes(canon({"version": "v1", "entries": []}))

    def k(self, name):
        return str(self.keys / name)

    def sign_args(self, case, key="ci.key", out="manifest.attest.json"):
        return ["sign", "--manifest", str(case / "manifest.json"), "--key", self.k(key),
                "--trust-bundle", self.k("bundle.json"), "--revocations", self.k("revs.json"),
                "--out", str(case / out), "--source-commit", COMMIT,
                "--built-at", "2026-05-28T20:26:40Z", *TIME]

    def verify_args(self, case, attest_name="manifest.attest.json", bundle="bundle.json", extra=()):
        return ["verify", "--manifest", str(case / "manifest.json"),
                "--attest", str(case / attest_name), "--spec", str(case / "spec.json"),
                "--result", str(case / "result.json"),
                "--trust-bundle", self.k(bundle), "--revocations", self.k("revs.json"),
                "--lock", self.k("lock.json"), "--allowlist", self.k("allow.json"),
                *TIME, *extra]


def verify_out(proc):
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return {"_stdout": proc.stdout, "_stderr": proc.stderr}


def checks_by_id(out):
    return {c["id"]: c for c in out.get("checks", [])}


def flip_one_byte(path):
    data = bytearray(path.read_bytes())
    i = len(data) // 2
    data[i] ^= 0x01
    path.write_bytes(bytes(data))


def main():
    for what, value in (("sigil（PATH か SIGIL）", SIGIL), ("forge-attest（FORGE_ATTEST）", FORGE)):
        if not value:
            print(f"NG: {what} が見つからない")
            return 1
    with tempfile.TemporaryDirectory(prefix="sumitsubo-stage4-") as tmp:
        tmp = Path(tmp)
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        fx = Fixture(tmp)

        # 生成: 正常な板金ブラケット仕様から STEP/STL/DXF と検査結果 JSON を作る。
        base = tmp / "base"
        base.mkdir()
        shutil.copy(HERE / "examples" / "mounting_bracket.json", base / "spec.json")
        proc = run([sys.executable, str(HERE / "sumitsubo.py"), "spec.json",
                    "--checker", checker, "--judge", judge, "--python", BACKEND_PYTHON], base)
        (base / "result.json").write_text(proc.stdout, encoding="utf-8")
        result = json.loads(proc.stdout)
        check("生成: 終了0・overall pass", proc.returncode == 0 and result.get("overall") == "pass",
              f"code={proc.returncode} {proc.stderr}")

        # (1) マニフェスト作成: 仕様・パラメータ・バックエンド版・検査結果・生成物ハッシュが入る。
        proc = attest("manifest", "--spec", "spec.json", "--result", "result.json",
                      "--out", "manifest.json", cwd=base)
        check("manifest: 終了0", proc.returncode == 0, proc.stderr)
        m = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        check("manifest: schema", m.get("schema") == "sumitsubo-manifest-v1")
        check("manifest: 仕様の写しとハッシュ",
              m["spec"]["content"] == json.loads((base / "spec.json").read_text(encoding="utf-8"))
              and len(m["spec"]["sha256"]) == 64)
        check("manifest: 生成パラメータ", m["params"].get("thickness_mm") == 3.0
              and m["params"].get("bend_radius_mm") == 3.0, str(m.get("params")))
        check("manifest: バックエンド版", m["backend"]["packages"].get("build123d") == "0.14.0"
              and m["backend"].get("requirements_sha256"), str(m.get("backend")))
        pinned = [l.split("==")[0] for l in (HERE / "requirements-backend.txt").read_text().split()
                  if "==" in l]
        check("manifest: 版固定した依存一式の導入版がすべて入る",
              sorted(m["backend"]["packages"]) == sorted(pinned), str(sorted(m["backend"]["packages"])))
        check("manifest: 固定版との違いの一覧（版固定どおりなら空）",
              m["backend"].get("pin_mismatch") == [], str(m["backend"].get("pin_mismatch")))
        check("manifest: 検査結果", m["result"]["overall"] == "pass"
              and m["result"]["conformance"] == "pass" and len(m["result"]["checks"]) > 0)
        fmts = sorted(a["format"] for a in m["artifacts"])
        check("manifest: 生成物 STEP/STL/DXF のハッシュ", fmts == ["dxf", "step", "stl"], str(fmts))
        for a in m["artifacts"]:
            digest = hashlib.sha256((base / "out" / a["name"]).read_bytes()).hexdigest()
            check(f"manifest: {a['format']} のハッシュが実物と一致", digest == a["sha256"])
        check("manifest: 同定の注記（再現性は主張しない）", "再現性" in m.get("identity_note", ""))
        proc = attest("manifest", "--spec", "spec.json", "--result", "result.json",
                      "--out", "manifest2.json", cwd=base)
        check("manifest: 同じ入力から同じバイト列（時刻を含まない）",
              (base / "manifest.json").read_bytes() == (base / "manifest2.json").read_bytes())
        (base / "manifest2.json").unlink()
        proc = attest("manifest", "--spec", "spec.json", "--result", "result.json",
                      "--out", "manifest.json", cwd=base)
        check("manifest: 既存の出力を上書きしない", proc.returncode == 2 and "上書きしない" in proc.stderr)

        # 別の仕様で判定した結果はマニフェストに束ねない。
        other = copy.deepcopy(result["spec"])
        other["dimensions"][0]["nominal_mm"] = 70
        (base / "other_spec.json").write_text(json.dumps(other), encoding="utf-8")
        proc = attest("manifest", "--spec", "other_spec.json", "--result", "result.json",
                      "--out", "bad_manifest.json", cwd=base)
        check("manifest: 検査結果の spec と仕様が違えば作らない",
              proc.returncode == 2 and not (base / "bad_manifest.json").exists(), proc.stderr)

        # (2) 署名。
        proc = attest(*fx.sign_args(base), cwd=base)
        check("sign: 終了0", proc.returncode == 0, proc.stderr)
        envelope = json.loads((base / "manifest.attest.json").read_text(encoding="utf-8"))
        payload = envelope["payload"]
        check("sign: 証明は manifest のハッシュを指す",
              payload["artifact_sha256"] == hashlib.sha256((base / "manifest.json").read_bytes()).hexdigest())
        check("sign: 種別・名前・版", payload["artifact_kind"] == "sumitsubo-manifest"
              and payload["artifact_name"] == "mounting_bracket.manifest"
              and payload["artifact_version"] == "0.1.0", str(payload))
        fx.ci.priv.public_key().verify(bytes.fromhex(envelope["signature"]), PREFIX + canon(payload),
                                       ec.ECDSA(hashes.SHA256()))
        check("sign: Python（cryptography）が独立に署名を検証できる", True)

        # (3) 正常系の検証。
        proc = attest(*fx.verify_args(base), cwd=base)
        out = verify_out(proc)
        cs = checks_by_id(out)
        check("verify 正常系: 終了0・verified pass", proc.returncode == 0 and out.get("verified") == "pass",
              f"code={proc.returncode} {out}")
        check("verify 正常系: 署名 Verified", out.get("signature", {}).get("result") == "Verified"
              and cs.get("signature", {}).get("status") == "pass")
        check("verify 正常系: 全照合 pass", all(c["status"] == "pass" for c in out.get("checks", [])),
              str([c for c in out.get("checks", []) if c["status"] != "pass"]))
        check("verify 正常系: manifest_sha256", out.get("manifest_sha256") == payload["artifact_sha256"])
        check("verify 正常系: 入力ファイルの生のハッシュ（表示側の差し替え検出用）",
              out.get("inputs") == {
                  "spec_file_sha256": hashlib.sha256((base / "spec.json").read_bytes()).hexdigest(),
                  "result_file_sha256": hashlib.sha256((base / "result.json").read_bytes()).hexdigest()},
              str(out.get("inputs")))
        proc = attest(*fx.verify_args(base, extra=("--report", str(base / "verify.json"))), cwd=base)
        check("verify: --report に標準出力と同じ内容", proc.returncode == 0
              and (base / "verify.json").read_text(encoding="utf-8") == proc.stdout)

        def case(name):
            d = tmp / name
            shutil.copytree(base, d)
            for f in ("verify.json",):
                (d / f).unlink(missing_ok=True)
            return d

        # (4) 生成物を1バイト変えると検証が落ちる（STEP/STL/DXF それぞれ）。
        for a in m["artifacts"]:
            d = case(f"flip_{a['format']}")
            flip_one_byte(d / "out" / a["name"])
            proc = attest(*fx.verify_args(d), cwd=d)
            out = verify_out(proc)
            cs = checks_by_id(out)
            cid = f"artifact:{a['format']}:{a['name']}"
            check(f"1バイト改変 {a['format']}: 終了1・verified fail",
                  proc.returncode == 1 and out.get("verified") == "fail", f"code={proc.returncode} {out}")
            check(f"1バイト改変 {a['format']}: 該当生成物の照合が fail", cs.get(cid, {}).get("status") == "fail")
            check(f"1バイト改変 {a['format']}: 署名自体は Verified のまま（manifest は無改変）",
                  cs.get("signature", {}).get("status") == "pass")

        # (5) 仕様を変えると落ちる。
        d = case("spec_changed")
        s = json.loads((d / "spec.json").read_text(encoding="utf-8"))
        s["material"]["thickness_mm"]["tol_plus"] = 0.2
        (d / "spec.json").write_text(json.dumps(s), encoding="utf-8")
        proc = attest(*fx.verify_args(d), cwd=d)
        out = verify_out(proc)
        cs = checks_by_id(out)
        check("仕様変更: 終了1・verified fail", proc.returncode == 1 and out.get("verified") == "fail")
        check("仕様変更: spec の照合が fail", cs.get("spec", {}).get("status") == "fail")

        # 空白だけの違いは仕様の変更ではない（正規化 JSON で同定する）。
        d = case("spec_reformatted")
        s = json.loads((d / "spec.json").read_text(encoding="utf-8"))
        (d / "spec.json").write_text(json.dumps(s, indent=4), encoding="utf-8")
        proc = attest(*fx.verify_args(d), cwd=d)
        check("仕様の空白だけの違い: 終了0", proc.returncode == 0, proc.stdout)

        # (6) 検査結果を変えると落ちる（状態の書き換え・項目の書き換え）。
        d = case("result_status_changed")
        r = json.loads((d / "result.json").read_text(encoding="utf-8"))
        r["checks"][0]["status"] = "fail"
        (d / "result.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
        proc = attest(*fx.verify_args(d), cwd=d)
        out = verify_out(proc)
        cs = checks_by_id(out)
        check("検査結果変更（status）: 終了1・result fail",
              proc.returncode == 1 and cs.get("result", {}).get("status") == "fail")
        d = case("result_measured_changed")
        r = json.loads((d / "result.json").read_text(encoding="utf-8"))
        r["checks"][0]["reason"] = (r["checks"][0].get("reason") or "") + "（書き換え）"
        (d / "result.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
        proc = attest(*fx.verify_args(d), cwd=d)
        out = verify_out(proc)
        check("検査結果変更（理由の文言）: 終了1・result fail",
              proc.returncode == 1 and checks_by_id(out).get("result", {}).get("status") == "fail")

        # (7) マニフェスト自体を改ざんすると署名検証が落ちる
        #     （改変した生成物のハッシュに書き換えて辻褄を合わせても通らない）。
        d = case("manifest_tampered")
        flip_one_byte(d / "out" / "mounting_bracket.step")
        mt = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        for a in mt["artifacts"]:
            if a["format"] == "step":
                a["sha256"] = hashlib.sha256((d / "out" / a["name"]).read_bytes()).hexdigest()
        (d / "manifest.json").write_bytes(canon(mt))
        proc = attest(*fx.verify_args(d), cwd=d)
        out = verify_out(proc)
        cs = checks_by_id(out)
        check("マニフェスト改ざん: 終了1・署名 fail",
              proc.returncode == 1 and cs.get("signature", {}).get("status") == "fail"
              and out.get("signature", {}).get("result") == "InvalidSignature", str(out.get("signature")))

        # (8) 信頼束に無い鍵の署名は落ちる。
        d = case("stranger")
        proc = attest(*fx.sign_args(d, key="stranger.key", out="stranger.attest.json"), cwd=d)
        check("信頼束に無い鍵: sign は拒否（終了2）", proc.returncode == 2)
        bundle2 = fx.keys / "bundle_with_stranger.json"
        bundle2.write_bytes(canon({"version": "v1", "keys": [fx.ci.entry(), fx.pol.entry(), fx.stranger.entry()]}))
        args = fx.sign_args(d, key="stranger.key", out="stranger.attest.json")
        args[args.index("--trust-bundle") + 1] = str(bundle2)
        proc = attest(*args, cwd=d)
        check("別の信頼束で署名した証明を作る", proc.returncode == 0, proc.stderr)
        proc = attest(*fx.verify_args(d, attest_name="stranger.attest.json"), cwd=d)
        out = verify_out(proc)
        check("信頼束に無い鍵: 検証は fail", proc.returncode == 1
              and checks_by_id(out).get("signature", {}).get("status") == "fail", str(out.get("signature")))

        # (9) 生成物が無い → fail。
        d = case("missing_artifact")
        (d / "out" / "mounting_bracket.dxf").unlink()
        proc = attest(*fx.verify_args(d), cwd=d)
        out = verify_out(proc)
        check("生成物の欠落: 終了1",
              proc.returncode == 1
              and checks_by_id(out).get("artifact:dxf:mounting_bracket.dxf", {}).get("status") == "fail")

        # (10) 署名を検証できない（信頼束が読めない）→ unverified（合格と偽らない）。
        d = case("no_bundle")
        proc = attest(*fx.verify_args(d, bundle="missing-bundle.json"), cwd=d)
        out = verify_out(proc)
        check("信頼束が読めない: 終了2・verified unverified",
              proc.returncode == 2 and out.get("verified") == "unverified"
              and checks_by_id(out).get("signature", {}).get("status") == "unverified", str(out))

        # (10b) forge-attest の実行ファイルが無い・起動できない → unverified の結果 JSON（終了2）。
        d = case("no_forge_binary")
        proc = run([sys.executable, str(HERE / "attest.py"), *fx.verify_args(d),
                    "--forge-attest", str(d / "no-such-forge-attest")], d)
        out = verify_out(proc)
        check("forge-attest を起動できない: 終了2・結果 JSON は unverified",
              proc.returncode == 2 and out.get("verified") == "unverified"
              and checks_by_id(out).get("signature", {}).get("status") == "unverified"
              and out.get("signature", {}).get("forge_attest_exit") is None, str(out))
        env = {k: v for k, v in os.environ.items() if k != "FORGE_ATTEST"}
        env["PATH"] = str(d / "empty-path")
        proc = subprocess.run([sys.executable, str(HERE / "attest.py"), *fx.verify_args(d)],
                              cwd=d, capture_output=True, text=True, env=env)
        out = verify_out(proc)
        check("forge-attest が見つからない: 終了2・結果 JSON は unverified",
              proc.returncode == 2 and out.get("verified") == "unverified"
              and checks_by_id(out).get("signature", {}).get("status") == "unverified", str(out))

        # (10c) 壊れたマニフェスト（schema は正しいが中身の型が壊れている）でも
        # 例外で終わらず、fail チェックの結果 JSON を出す（Codex レビュー指摘）。
        broken_variants = [
            ("spec_null", lambda m: m.update(spec=None)),
            ("result_string", lambda m: m.update(result="broken")),
            ("part_null", lambda m: m.update(part=None)),
            ("artifacts_object", lambda m: m.update(artifacts={})),
            ("artifact_entry_null", lambda m: m.update(artifacts=[None])),
            ("artifact_name_number",
             lambda m: m["artifacts"][0].update(name=42)),
            ("artifact_name_array",
             lambda m: m["artifacts"][0].update(name=["x"])),
            ("artifact_format_object",
             lambda m: m["artifacts"][0].update(format={"x": 1})),
            ("schema_wrong", lambda m: m.update(schema="other")),
        ]
        for name, mutate in broken_variants:
            d = case(f"broken_{name}")
            broken = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            mutate(broken)
            (d / "manifest.json").write_text(json.dumps(broken), encoding="utf-8")
            proc = attest(*fx.verify_args(d), cwd=d)
            out = verify_out(proc)
            check(f"壊れたマニフェスト {name}: 終了1・結果 JSON は fail",
                  proc.returncode == 1 and out.get("verified") == "fail"
                  and checks_by_id(out).get("manifest_structure", {}).get("status") == "fail"
                  and "signature" in checks_by_id(out),
                  f"code={proc.returncode} {proc.stdout} {proc.stderr}")
        # マニフェスト自体がオブジェクトでない場合も同じ。
        d = case("broken_manifest_list")
        (d / "manifest.json").write_text("[1, 2, 3]", encoding="utf-8")
        proc = attest(*fx.verify_args(d), cwd=d)
        out = verify_out(proc)
        check("壊れたマニフェスト manifest_list: 終了1・結果 JSON は fail",
              proc.returncode == 1 and out.get("verified") == "fail"
              and checks_by_id(out).get("manifest_structure", {}).get("status") == "fail",
              f"code={proc.returncode} {proc.stdout} {proc.stderr}")

        # (11) --artifacts-dir で生成物の場所を変えられる。
        d = case("moved")
        shutil.move(str(d / "out"), str(d / "elsewhere"))
        proc = attest(*fx.verify_args(d, extra=("--artifacts-dir", str(d / "elsewhere"))), cwd=d)
        check("--artifacts-dir: 終了0", proc.returncode == 0, proc.stdout)

        # (12) 秘密鍵の中身がどこにも出ない（標準出力・マニフェスト・証明・検証結果）。
        blobs = [p.read_bytes() for p in base.rglob("*.json")]
        leaked = any(n in b for b in blobs for s in fx.secrets for n in leak_needles(s))
        check("秘密鍵の中身がファイルに出ない", not leaked)

    if failures:
        print(f"失敗: {len(failures)} 件")
        return 1
    print("全テスト合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
