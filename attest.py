#!/usr/bin/env python3
"""Sumitsubo 段4 出所証明 CLI（マニフェストの作成・署名・検証）。

「どの仕様から、どのパラメータ・どの道具の版で、どの検査結果を経て生まれた
生成物か」をマニフェスト（正規化 JSON）にまとめ、forge-attest
（goodnasubi/sigil-forge-attest）でマニフェストを成果物として署名・検証する。

  manifest  仕様 JSON・検査結果 JSON（sumitsubo.py の出力）・生成物から
            マニフェストを作る。時刻は入れない（同じ入力から同じバイト列）。
            材料カタログ参照仕様ではカタログ（--materials、既定は
            materials/catalog.json）の SHA-256 と解決結果も含め、verify で
            手元のカタログと照合する（改変で検証が落ちる。段5b）。
            アセンブリ仕様（段5c）では部品仕様と外部STEP keepout の
            パス・SHA-256 も含め、verify で手元のファイルと照合する。
  sign      forge-attest sign でマニフェストに署名し、証明（attest）を作る。
  verify    forge-attest verify でマニフェストの署名を検証し、さらに手元の
            仕様・検査結果・生成物を再計算したハッシュとマニフェストの記載を
            照合する。結果は機械可読 JSON（Atelier の入力）で標準出力へ出す。

ハッシュは「その時点の成果物の同定」に使うもので、再生成したときのバイト列の
完全一致（再現性）は主張しない（STEP には生成時刻等が入り得る。ADR 0001 決定8、
ADR 0005）。再現性は「仕様＋版固定で再生成し、測定値が一致すること」で示す。

鍵・信頼束・失効一覧・ロック表・許可表・ポリシー・時刻の旗は forge-attest の
形式と意味のまま渡す（鍵は 0600 の 32 バイトの生のスカラー。中身は読まない）。
本 CLI は秘密鍵を読まず、パスを forge-attest へ渡すだけである。

使い方:
  attest.py manifest --spec SPEC --result RESULT --out MANIFEST
                     [--python <build123d入りPython>] [--artifacts-dir DIR]
                     [--materials <材料カタログJSON>]
  attest.py sign     --manifest MANIFEST --key KEY --trust-bundle B --revocations R
                     --out ATTEST --source-commit SHA [--source-repo O/R]
                     [--built-at T] <時刻の旗> [--forge-attest BIN]
  attest.py verify   --manifest MANIFEST --attest ATTEST --spec SPEC --result RESULT
                     --trust-bundle B --revocations R --lock L --allowlist W
                     [--policy P] [--artifacts-dir DIR] [--report FILE]
                     [--materials <材料カタログJSON>]
                     <時刻の旗> [--forge-attest BIN]

  時刻の旗: --clock-error SEC | --time-lower S --time-upper S | --time-supply FILE
  --forge-attest 既定は環境変数 FORGE_ATTEST、なければ PATH の forge-attest。

終了コード:
  manifest / sign: 0 = 成功、2 = 入力の誤り・実行できない（標準エラーに理由）。
  verify: 0 = 全照合が合格（verified pass）、1 = いずれかが不合格（fail）、
          2 = 署名を検証できなかった（unverified。時刻・信頼束の読めない等）。
          verify は 0〜2 のどれでも結果 JSON を標準出力へ出す。
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sumitsubo import catalog_ref, generation_params, is_assembly_spec  # noqa: E402

MANIFEST_SCHEMA = "sumitsubo-manifest-v1"
VERIFY_SCHEMA = "sumitsubo-verify-v1"
ARTIFACT_KIND = "sumitsubo-manifest"
DEFAULT_SOURCE_REPO = "goodnasubi/sigil-sumitsubo-line"
BACKEND_PACKAGES = ("build123d", "cadquery-ocp-novtk", "ezdxf")
IDENTITY_NOTE = (
    "ハッシュはマニフェスト作成時点の成果物の同定であり、再生成したときのバイト列の"
    "完全一致（再現性）は主張しない。再現性は仕様と版固定で再生成し測定値が一致する"
    "ことで示す。")
MAX_JSON_BYTES = 4 * 1024 * 1024


class InputError(Exception):
    pass


def as_dict(value):
    """JSON オブジェクトでなければ空の辞書として扱う（壊れた入力で例外にしない）。"""
    return value if isinstance(value, dict) else {}


def as_list(value):
    """JSON 配列でなければ空のリストとして扱う（壊れた入力で例外にしない）。"""
    return value if isinstance(value, list) else []


def canonical_bytes(obj):
    """正規化 JSON（キー辞書順・空白なし・UTF-8）。ハッシュとマニフェスト本体に使う。"""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(64 * 1024)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def read_json(path, what):
    p = Path(path)
    try:
        if p.stat().st_size > MAX_JSON_BYTES:
            raise InputError(f"{what} が大きすぎる（{MAX_JSON_BYTES} バイトまで）: {path}")
        return json.loads(p.read_text(encoding="utf-8"))
    except InputError:
        raise
    except (OSError, ValueError) as e:
        raise InputError(f"{what} を読めない: {path}: {e}") from e


def pinned_requirements():
    """requirements-backend.txt の「名前==版」を読む（宣言された信頼基盤の一覧）。"""
    req = HERE / "requirements-backend.txt"
    pins = {}
    for line in req.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        name, sep, version = line.partition("==")
        if not sep:
            raise InputError(f"requirements-backend.txt の行が「名前==版」でない: {line}")
        pins[name.strip()] = version.strip()
    return pins


def backend_versions(python):
    """build123d 入り Python から、版固定した依存一式の導入版を取り出す。

    記録するのは実際に導入されている版で、固定版と違うものは pin_mismatch に並べる
    （マニフェストは事実を記録する。違いを隠さず、合否の判定もしない）。"""
    pins = pinned_requirements()
    for n in BACKEND_PACKAGES:
        if n not in pins:
            raise InputError(f"requirements-backend.txt に {n} が無い")
    code = (
        "import json, sys, importlib.metadata as m\n"
        "names = json.loads(sys.argv[1])\n"
        "out = {}\n"
        "for n in names:\n"
        "    try:\n"
        "        out[n] = m.version(n)\n"
        "    except m.PackageNotFoundError:\n"
        "        out[n] = None\n"
        "print(json.dumps({'python': sys.version.split()[0], 'packages': out}))\n")
    proc = subprocess.run([python, "-I", "-c", code, json.dumps(sorted(pins))],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise InputError(f"バックエンドの版を取得できない（{python}）: {proc.stderr.strip()}")
    info = json.loads(proc.stdout)
    missing = [n for n in BACKEND_PACKAGES if info["packages"].get(n) is None]
    if missing:
        raise InputError(f"バックエンドのパッケージが見つからない: {', '.join(missing)}（{python}）")
    info["pin_mismatch"] = [
        {"name": n, "pinned": v, "installed": info["packages"].get(n)}
        for n, v in sorted(pins.items()) if info["packages"].get(n) != v]
    return info


def requirements_sha256():
    return sha256_file(HERE / "requirements-backend.txt")[0]


def source_commit_of_tool():
    """本 CLI の置かれたリポジトリのコミット（取れなければ null）。マニフェストの参考情報。"""
    try:
        proc = subprocess.run(["git", "-C", str(HERE), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    out = proc.stdout.strip()
    return out if proc.returncode == 0 and len(out) == 40 else None


def declared_dir(spec, fmt):
    for w in as_list(as_dict(as_dict(spec).get("effects")).get("writes")):
        if as_dict(w).get("format") == fmt:
            d = as_dict(w).get("dir")
            return d if isinstance(d, str) else None
    return None


def artifact_path(spec, fmt, name, artifacts_dir):
    """生成物の場所。--artifacts-dir があればそこ、なければ宣言フォルダ（作業ディレクトリ相対）。"""
    if not isinstance(name, str) or Path(name).name != name or name in ("", ".", ".."):
        raise InputError(f"生成物の名前が不正: {name!r}")
    if artifacts_dir is not None:
        return Path(artifacts_dir) / name
    d = declared_dir(spec, fmt)
    if d is None:
        raise InputError(f"形式 {fmt} の宣言フォルダが仕様に無い（--artifacts-dir で指定する）")
    return Path.cwd() / d / name


def result_summary(result):
    result = as_dict(result)
    keys = ("stage1", "stage2", "stage3", "stage5c", "stage5d", "stage5e", "overall", "conformance")
    out = {k: result.get(k) for k in keys}
    out["checks"] = [{"id": as_dict(c).get("id"), "scope": as_dict(c).get("scope"),
                      "status": as_dict(c).get("status")}
                     for c in as_list(result.get("checks"))]
    return out


# --- アセンブリ（段5c） -------------------------------------------------------

def assembly_ref_file(spec_path, rel_path, what):
    """アセンブリ仕様からの相対パスで参照ファイルの場所を決める。"""
    if spec_path is None:
        raise InputError("アセンブリのマニフェストには仕様ファイルの場所が必要")
    if not isinstance(rel_path, str) or not rel_path or Path(rel_path).is_absolute():
        raise InputError(f"{what} のパスが相対パスでない: {rel_path!r}")
    target = Path(spec_path).resolve().parent / rel_path
    if target.is_symlink() or not target.is_file():
        raise InputError(f"{what} が見つからない（またはシンボリックリンク）: {rel_path}")
    return target


def assembly_result_instances(result):
    assembly = as_dict(result.get("assembly"))
    return {as_dict(i).get("instance"): as_dict(i)
            for i in as_list(assembly.get("instances"))}


def build_assembly_info(spec, result, spec_path, materials_path):
    """部品仕様・外部STEPのハッシュを手元のファイルで確かめて束ねる。

    宣言・検査結果・手元のファイルの三者が一致しない場合は束ねない
    （生成後に参照先が変わった成果物を証明しないため）。
    """
    instances = assembly_result_instances(result)
    part_specs = []
    material_catalogs = []
    for part in as_list(spec.get("parts")):
        part = as_dict(part)
        ref = as_dict(part.get("spec"))
        instance = part.get("instance")
        path = assembly_ref_file(spec_path, ref.get("path"),
                                 f"部品仕様（{instance}）")
        digest, size = sha256_file(path)
        meta = as_dict(instances.get(instance, {}).get("part_spec"))
        if digest != ref.get("sha256") or meta.get("sha256") != digest:
            raise InputError(
                f"部品仕様が宣言・検査結果と一致しない（生成後に変わった）: {instance}")
        part_specs.append({
            "instance": instance, "path": ref.get("path"),
            "name": ref.get("name"), "version": ref.get("version"),
            "bytes": size, "sha256": digest,
            "placement": part.get("placement"),
        })
        catalog = instances.get(instance, {}).get("material_catalog")
        if catalog is not None:
            catalog = as_dict(catalog)
            cat_path = Path(materials_path) if materials_path \
                else HERE / "materials" / "catalog.json"
            if not cat_path.is_file() or cat_path.is_symlink():
                raise InputError(f"材料カタログが見つからない: {cat_path}")
            cat_digest, cat_size = sha256_file(cat_path)
            if catalog.get("sha256") != cat_digest:
                raise InputError("材料カタログが生成時から変わっている")
            material_catalogs.append({
                "instance": instance, "id": catalog.get("id"),
                "version": catalog.get("version"),
                "catalog_file": cat_path.name, "bytes": cat_size,
                "sha256": cat_digest,
            })
    external_shapes = []
    for ext in as_list(spec.get("external")):
        ext = as_dict(ext)
        ref = as_dict(ext.get("step"))
        instance = ext.get("instance")
        path = assembly_ref_file(spec_path, ref.get("path"),
                                 f"外部STEP（{instance}）")
        digest, size = sha256_file(path)
        meta = as_dict(instances.get(instance, {}).get("external_step"))
        if digest != ref.get("sha256") or meta.get("sha256") != digest:
            raise InputError(
                f"外部STEPが宣言・検査結果と一致しない（生成後に変わった）: {instance}")
        external_shapes.append({
            "instance": instance, "path": ref.get("path"),
            "bytes": size, "sha256": digest,
            "placement": ext.get("placement"),
        })
    info = {
        "name": spec.get("name"), "version": spec.get("version"),
        "part_specs": part_specs,
        "external_shapes": external_shapes,
        "keepout_boxes": spec.get("keepout_boxes") or [],
        "interference": spec.get("interference"),
        "constraints": spec.get("constraints") or [],
    }
    if material_catalogs:
        info["material_catalogs"] = material_catalogs
    params = {
        "parts": [{"instance": p["instance"], "placement": p["placement"]}
                  for p in part_specs],
        "external": [{"instance": e["instance"], "placement": e["placement"]}
                     for e in external_shapes],
        "keepout_boxes": info["keepout_boxes"],
        "interference": info["interference"],
        "constraints": info["constraints"],
    }
    return info, params


def verify_assembly_contents(manifest, spec, result, spec_path, materials_path):
    """マニフェストのアセンブリ記載と手元の参照ファイルを照合する。"""
    checks = []
    info = as_dict(manifest.get("assembly"))
    instances = assembly_result_instances(result)
    if not info:
        checks.append(check("assembly", "fail",
                            "アセンブリ仕様なのにマニフェストに assembly の記載が無い"))
        return checks
    for entry in as_list(info.get("part_specs")):
        entry = as_dict(entry)
        instance = entry.get("instance")
        cid = f"part_spec:{instance}"
        try:
            path = assembly_ref_file(spec_path, entry.get("path"),
                                     f"部品仕様（{instance}）")
        except InputError as e:
            checks.append(check(cid, "fail", str(e), entry.get("sha256"), None))
            continue
        digest, size = sha256_file(path)
        meta = as_dict(instances.get(instance, {}).get("part_spec"))
        ok = (digest == entry.get("sha256") and size == entry.get("bytes")
              and meta.get("sha256") == digest)
        checks.append(check(cid, "pass" if ok else "fail",
                            "部品仕様のハッシュがマニフェストと一致する" if ok
                            else "部品仕様のハッシュがマニフェストと一致しない（変更された）",
                            entry.get("sha256"), digest))
    for entry in as_list(info.get("external_shapes")):
        entry = as_dict(entry)
        instance = entry.get("instance")
        cid = f"external_shape:{instance}"
        try:
            path = assembly_ref_file(spec_path, entry.get("path"),
                                     f"外部STEP（{instance}）")
        except InputError as e:
            checks.append(check(cid, "fail", str(e), entry.get("sha256"), None))
            continue
        digest, size = sha256_file(path)
        meta = as_dict(instances.get(instance, {}).get("external_step"))
        ok = (digest == entry.get("sha256") and size == entry.get("bytes")
              and meta.get("sha256") == digest)
        checks.append(check(cid, "pass" if ok else "fail",
                            "外部STEPのハッシュがマニフェストと一致する" if ok
                            else "外部STEPのハッシュがマニフェストと一致しない（変更された）",
                            entry.get("sha256"), digest))
    for entry in as_list(info.get("material_catalogs")):
        entry = as_dict(entry)
        instance = entry.get("instance")
        cid = f"material_catalog:{instance}"
        path = Path(materials_path) if materials_path \
            else HERE / "materials" / "catalog.json"
        if not path.is_file() or path.is_symlink():
            checks.append(check(cid, "fail",
                                f"材料カタログが見つからない: {path}",
                                entry.get("sha256"), None))
            continue
        digest, size = sha256_file(path)
        ok = digest == entry.get("sha256") and size == entry.get("bytes")
        checks.append(check(cid, "pass" if ok else "fail",
                            "材料カタログのハッシュがマニフェストと一致する" if ok
                            else "材料カタログのハッシュがマニフェストと一致しない（変更された）",
                            entry.get("sha256"), digest))
    # 宣言側の参照がマニフェストから欠けていないか
    declared_parts = {as_dict(p).get("instance") for p in as_list(spec.get("parts"))}
    listed_parts = {as_dict(p).get("instance") for p in as_list(info.get("part_specs"))}
    declared_ext = {as_dict(e).get("instance") for e in as_list(spec.get("external"))}
    listed_ext = {as_dict(e).get("instance") for e in as_list(info.get("external_shapes"))}
    ok = declared_parts == listed_parts and declared_ext == listed_ext
    checks.append(check("assembly_ref_list", "pass" if ok else "fail",
                        "部品仕様・外部STEPの一覧が仕様とマニフェストで一致する" if ok
                        else "部品仕様・外部STEPの一覧が仕様とマニフェストで一致しない"))
    return checks


# --- manifest ---------------------------------------------------------------

def build_manifest(spec, result, python, artifacts_dir, materials_path=None, spec_path=None):
    if not isinstance(spec, dict) or not isinstance(result, dict):
        raise InputError("仕様と検査結果は JSON オブジェクトである必要がある")
    if "spec" not in result:
        raise InputError("検査結果に宣言仕様の写し spec が無い（sumitsubo.py の出力を渡す）")
    if canonical_bytes(result["spec"]) != canonical_bytes(spec):
        raise InputError("検査結果の spec が渡された仕様と一致しない（別の仕様で判定した結果は束ねない）")
    if result.get("name") not in (None, spec.get("name")):
        raise InputError("検査結果の部品名が仕様と一致しない")

    artifacts = []
    for f in result.get("files", []) or []:
        fmt = f.get("format")
        name = Path(f.get("path", "")).name
        path = artifact_path(spec, fmt, name, artifacts_dir)
        if not path.is_file() or path.is_symlink():
            raise InputError(f"生成物が見つからない（またはシンボリックリンク）: {path}")
        digest, size = sha256_file(path)
        if f.get("bytes") is not None and f["bytes"] != size:
            raise InputError(f"生成物の大きさが検査結果の記録と違う（生成後に変わった）: {path}")
        artifacts.append({"format": fmt, "name": name, "bytes": size, "sha256": digest})
    artifacts.sort(key=lambda a: (a["format"] or "", a["name"]))

    if is_assembly_spec(spec):
        # アセンブリ（段5c）: 部品仕様・外部STEPのハッシュを含める。
        info, params = build_assembly_info(spec, result, spec_path, materials_path)
        backend = backend_versions(python)
        return {
            "schema": MANIFEST_SCHEMA,
            "part": {"name": spec.get("name"), "version": spec.get("version")},
            "assembly": info,
            "spec": {"sha256": sha256_hex(canonical_bytes(spec)), "content": spec},
            "params": params,
            "backend": {
                "name": "build123d",
                "python": backend["python"],
                "packages": backend["packages"],
                "pin_mismatch": backend["pin_mismatch"],
                "requirements_sha256": requirements_sha256(),
            },
            "tool": {"repo": DEFAULT_SOURCE_REPO, "commit": source_commit_of_tool()},
            "result": dict(result_summary(result),
                           sha256=sha256_hex(canonical_bytes(result))),
            "artifacts": artifacts,
            "identity_note": IDENTITY_NOTE,
        }

    # 材料カタログ（段5b）: 参照仕様ではカタログのハッシュと解決結果を
    # マニフェストに含める。生成後にカタログが変わっていたら束ねない。
    ref = catalog_ref(spec)
    result_catalog = result.get("material_catalog")
    material_catalog = None
    resolved_catalog = None
    if ref is not None:
        reads = as_list(as_dict(spec.get("effects")).get("reads"))
        if "materials" not in reads:
            raise InputError("材料カタログの読み取りが effects.reads に宣言されていない")
        if not isinstance(result_catalog, dict):
            raise InputError("検査結果に材料カタログの解決結果 material_catalog が無い")
        if (result_catalog.get("id") != ref.get("id")
                or result_catalog.get("version") != ref.get("version")):
            raise InputError("検査結果の材料カタログ参照が仕様と一致しない")
        path = Path(materials_path) if materials_path else HERE / "materials" / "catalog.json"
        if not path.is_file() or path.is_symlink():
            raise InputError(f"材料カタログが見つからない（またはシンボリックリンク）: {path}")
        digest, size = sha256_file(path)
        if result_catalog.get("sha256") != digest:
            raise InputError("材料カタログが生成時から変わっている（ハッシュが検査結果と一致しない）")
        resolved_catalog = result_catalog
        material_catalog = {
            "id": ref.get("id"), "version": ref.get("version"),
            "catalog_file": path.name, "bytes": size, "sha256": digest,
            "density_g_cm3": result_catalog.get("density_g_cm3"),
            "density_source": result_catalog.get("density_source"),
            "k_status": result_catalog.get("k_status"),
            "k_factor": result_catalog.get("k_factor"),
            "k_source": result_catalog.get("k_source"),
        }
    elif result_catalog is not None:
        raise InputError("仕様は材料カタログを参照していないのに検査結果に解決結果がある")

    backend = backend_versions(python)
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "part": {"name": spec.get("name"), "version": spec.get("version")},
        "spec": {"sha256": sha256_hex(canonical_bytes(spec)), "content": spec},
        "params": generation_params(spec, resolved_catalog),
        "backend": {
            "name": "build123d",
            "python": backend["python"],
            "packages": backend["packages"],
            "pin_mismatch": backend["pin_mismatch"],
            "requirements_sha256": requirements_sha256(),
        },
        "tool": {"repo": DEFAULT_SOURCE_REPO, "commit": source_commit_of_tool()},
        "result": dict(result_summary(result), sha256=sha256_hex(canonical_bytes(result))),
        "artifacts": artifacts,
        "identity_note": IDENTITY_NOTE,
    }
    if material_catalog is not None:
        manifest["material_catalog"] = material_catalog
    return manifest


def cmd_manifest(args):
    spec = read_json(args.spec, "仕様 JSON")
    result = read_json(args.result, "検査結果 JSON")
    manifest = build_manifest(spec, result, args.python, args.artifacts_dir, args.materials, args.spec)
    out = Path(args.out)
    try:
        with open(out, "xb") as f:  # 既存は上書きしない（forge-attest と同じ排他的な作成）
            f.write(canonical_bytes(manifest) + b"\n")
    except FileExistsError as e:
        raise InputError(f"出力先が既にある（上書きしない）: {out}") from e
    print(f"manifest {out} sha256={sha256_file(out)[0]}")
    return 0


# --- forge-attest の呼び出し ---------------------------------------------------

def forge_binary(arg):
    b = arg or os.environ.get("FORGE_ATTEST") or shutil.which("forge-attest")
    if not b:
        raise InputError("forge-attest が見つからない（--forge-attest か環境変数 FORGE_ATTEST）")
    return b


def time_flags(args):
    flags = []
    if args.clock_error is not None:
        flags += ["--clock-error", args.clock_error]
    if args.time_lower is not None or args.time_upper is not None:
        if args.time_lower is None or args.time_upper is None:
            raise InputError("--time-lower と --time-upper は両方指定する")
        flags += ["--time-lower", args.time_lower, "--time-upper", args.time_upper]
    if args.time_supply is not None:
        flags += ["--time-supply", args.time_supply]
    if not flags:
        raise InputError("時刻の旗が無い（--clock-error / --time-lower と --time-upper / --time-supply）")
    return flags


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cmd_sign(args):
    manifest = read_json(args.manifest, "マニフェスト")
    if not isinstance(manifest, dict) or manifest.get("schema") != MANIFEST_SCHEMA:
        raise InputError(f"マニフェストの schema が {MANIFEST_SCHEMA} でない")
    part = as_dict(manifest.get("part"))
    argv = [forge_binary(args.forge_attest), "sign",
            "--key", args.key, "--trust-bundle", args.trust_bundle,
            "--revocations", args.revocations, "--artifact", args.manifest,
            "--out", args.out, "--kind", ARTIFACT_KIND,
            "--name", f"{part.get('name')}.manifest",
            "--version", str(part.get("version")),
            "--built-at", args.built_at or utc_now(),
            "--source-repo", args.source_repo, "--source-commit", args.source_commit]
    argv += time_flags(args)
    proc = subprocess.run(argv, capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return 0 if proc.returncode == 0 else 2


# --- verify -----------------------------------------------------------------

def check(cid, status, reason, expected=None, actual=None):
    return {"id": cid, "status": status, "reason": reason,
            "expected": expected, "actual": actual}


def unverified_signature(reason):
    c = check("signature", "unverified", "forge-attest が検証を実行できなかった: " + reason)
    signature = {"status": "unverified", "result": None, "action": None, "key_id": None,
                 "verified_at": None, "forge_attest_exit": None, "forge_attest_report": None}
    return c, signature


def verify_signature(args):
    # forge-attest の解決・起動に失敗しても「検証できなかった」（unverified）として
    # 通常の結果出力に流す。結果 JSON を出さずに終わると、表示側が状態を取れない。
    try:
        binary = forge_binary(args.forge_attest)
    except InputError as e:
        return unverified_signature(str(e))
    argv = [binary, "verify",
            "--artifact", args.manifest, "--attest", args.attest,
            "--trust-bundle", args.trust_bundle, "--revocations", args.revocations,
            "--lock", args.lock, "--allowlist", args.allowlist]
    if args.policy:
        argv += ["--policy", args.policy]
    argv += time_flags(args)
    try:
        proc = subprocess.run(argv, capture_output=True, text=True)
    except OSError as e:
        return unverified_signature(f"forge-attest を起動できなかった（{binary}）: {e}")
    report = None
    if proc.stdout.strip():
        try:
            report = json.loads(proc.stdout)
        except ValueError:
            report = None
    report = as_dict(report) or None
    if proc.returncode == 0 and report is not None and report.get("action") == "pass" \
            and as_dict(report.get("result")).get("name") == "Verified":
        c = check("signature", "pass", "forge-attest がマニフェストの署名を検証した（Verified）")
    elif proc.returncode == 0 and report is not None:
        # warn モードで通した（pass_warn）場合も「署名検証済み」とは言わない。
        name = as_dict(report.get("result")).get("name")
        c = check("signature", "fail",
                  f"forge-attest は通したが Verified ではない（{name}、{report.get('action')}）")
    elif proc.returncode == 1:
        name = as_dict((report or {}).get("result")).get("name")
        c = check("signature", "fail", f"forge-attest が署名検証を不合格にした（{name}）")
    else:
        c = check("signature", "unverified",
                  "forge-attest が検証を実行できなかった: " + proc.stderr.strip())
    signature = {
        "status": c["status"],
        "result": as_dict((report or {}).get("result")).get("name"),
        "action": (report or {}).get("action"),
        "key_id": (report or {}).get("key_id"),
        "verified_at": (report or {}).get("verified_at"),
        "forge_attest_exit": proc.returncode,
        "forge_attest_report": report,
    }
    return c, signature


def structure_problems(manifest, spec, result):
    """verify の入力（マニフェスト・仕様・検査結果）の構造の壊れを列挙する。

    壊れた入力（例: schema は正しいが "spec": null）で例外を出して結果 JSON を
    出さずに終わると、表示側（Atelier）が検証状態を取れない。構造の壊れは
    fail チェックとして通常の結果出力に流す（Codex レビュー指摘）。
    """
    problems = []
    if not isinstance(manifest, dict):
        problems.append("マニフェストが JSON オブジェクトでない")
        manifest = {}
    if manifest.get("schema") != MANIFEST_SCHEMA:
        problems.append(f"マニフェストの schema が {MANIFEST_SCHEMA} でない")
    for field in ("part", "spec", "result"):
        if not isinstance(manifest.get(field), dict):
            problems.append(f"マニフェストの {field} が JSON オブジェクトでない")
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list):
        problems.append("マニフェストの artifacts が JSON 配列でない")
    else:
        for i, a in enumerate(artifacts):
            if not isinstance(a, dict):
                problems.append(f"マニフェストの artifacts[{i}] が JSON オブジェクトでない")
                continue
            for field in ("format", "name", "sha256"):
                if not isinstance(a.get(field), str):
                    problems.append(f"マニフェストの artifacts[{i}].{field} が文字列でない")
            if not isinstance(a.get("bytes"), int) or isinstance(a.get("bytes"), bool):
                problems.append(f"マニフェストの artifacts[{i}].bytes が整数でない")
    assembly = manifest.get("assembly")
    if assembly is not None:
        if not isinstance(assembly, dict):
            problems.append("マニフェストの assembly が JSON オブジェクトでない")
        else:
            for field in ("part_specs", "external_shapes"):
                entries = assembly.get(field)
                if not isinstance(entries, list):
                    problems.append(f"マニフェストの assembly.{field} が JSON 配列でない")
                else:
                    for i, e in enumerate(entries):
                        if not isinstance(e, dict):
                            problems.append(
                                f"マニフェストの assembly.{field}[{i}] が JSON オブジェクトでない")
                            continue
                        for key in ("instance", "path", "sha256"):
                            if not isinstance(e.get(key), str):
                                problems.append(
                                    f"マニフェストの assembly.{field}[{i}].{key} が文字列でない")
    catalog = manifest.get("material_catalog")
    if catalog is not None:
        if not isinstance(catalog, dict):
            problems.append("マニフェストの material_catalog が JSON オブジェクトでない")
        else:
            for field in ("id", "version", "sha256"):
                if not isinstance(catalog.get(field), str):
                    problems.append(f"マニフェストの material_catalog.{field} が文字列でない")
    if not isinstance(spec, dict):
        problems.append("仕様 JSON が JSON オブジェクトでない")
    if not isinstance(result, dict):
        problems.append("検査結果 JSON が JSON オブジェクトでない")
    else:
        files = result.get("files")
        if files is not None and not isinstance(files, list):
            problems.append("検査結果の files が JSON 配列でない")
        elif isinstance(files, list):
            for i, f in enumerate(files):
                if not isinstance(f, dict):
                    problems.append(f"検査結果の files[{i}] が JSON オブジェクトでない")
                elif not isinstance(f.get("path"), str):
                    problems.append(f"検査結果の files[{i}].path が文字列でない")
    return problems


def verify_contents(manifest, spec, result, artifacts_dir, materials_path=None, spec_path=None):
    manifest = as_dict(manifest)
    result = as_dict(result)
    checks = []
    m_spec = as_dict(manifest.get("spec"))
    actual = sha256_hex(canonical_bytes(spec))
    ok = actual == m_spec.get("sha256") and canonical_bytes(m_spec.get("content")) == canonical_bytes(spec)
    checks.append(check("spec", "pass" if ok else "fail",
                        "仕様がマニフェストの記載と一致する" if ok
                        else "仕様がマニフェストの記載と一致しない",
                        m_spec.get("sha256"), actual))

    m_result = as_dict(manifest.get("result"))
    actual = sha256_hex(canonical_bytes(result))
    summary_ok = all(m_result.get(k) == v for k, v in result_summary(result).items())
    ok = actual == m_result.get("sha256") and summary_ok
    checks.append(check("result", "pass" if ok else "fail",
                        "検査結果がマニフェストの記載と一致する" if ok
                        else "検査結果がマニフェストの記載と一致しない",
                        m_result.get("sha256"), actual))

    ok = canonical_bytes(result.get("spec")) == canonical_bytes(spec)
    checks.append(check("result_spec", "pass" if ok else "fail",
                        "検査結果の spec が仕様と一致する" if ok
                        else "検査結果の spec が仕様と一致しない"))

    # 文字列でない format/name（配列・オブジェクト等）は集合に入れられない
    # （unhashable で TypeError）ため None に寄せる。構造の壊れ自体は
    # manifest_structure チェックで報告済み。
    def str_or_none(value):
        return value if isinstance(value, str) else None

    recorded = {(str_or_none(as_dict(f).get("format")),
                 Path(as_dict(f).get("path")).name
                 if isinstance(as_dict(f).get("path"), str) else None)
                for f in as_list(result.get("files"))}
    listed = {(str_or_none(as_dict(a).get("format")),
               str_or_none(as_dict(a).get("name")))
              for a in as_list(manifest.get("artifacts"))}
    ok = recorded == listed
    checks.append(check("artifact_list", "pass" if ok else "fail",
                        "生成物の一覧が検査結果とマニフェストで一致する" if ok
                        else "生成物の一覧が検査結果とマニフェストで一致しない",
                        sorted(f"{a}:{b}" for a, b in listed),
                        sorted(f"{a}:{b}" for a, b in recorded)))

    # 材料カタログ（段5b）: マニフェストのハッシュと手元のカタログを照合する。
    ref = catalog_ref(spec) if isinstance(spec, dict) else None
    m_catalog = manifest.get("material_catalog")
    if ref is not None or m_catalog is not None:
        m_catalog = as_dict(m_catalog)
        result_catalog = as_dict(result.get("material_catalog"))
        path = Path(materials_path) if materials_path else HERE / "materials" / "catalog.json"
        if ref is None:
            checks.append(check("material_catalog", "fail",
                                "仕様は材料カタログを参照していないのにマニフェストに記載がある",
                                m_catalog.get("sha256"), None))
        elif not m_catalog:
            checks.append(check("material_catalog", "fail",
                                "仕様が材料カタログを参照しているのにマニフェストに記載が無い",
                                None, result_catalog.get("sha256")))
        elif (m_catalog.get("id") != ref.get("id")
              or m_catalog.get("version") != ref.get("version")):
            checks.append(check("material_catalog", "fail",
                                "マニフェストの材料カタログ参照が仕様と一致しない",
                                m_catalog.get("sha256"), result_catalog.get("sha256")))
        elif not path.is_file() or path.is_symlink():
            checks.append(check("material_catalog", "fail",
                                f"材料カタログが見つからない（またはシンボリックリンク）: {path}",
                                m_catalog.get("sha256"), None))
        else:
            digest, size = sha256_file(path)
            ok = (digest == m_catalog.get("sha256")
                  and size == m_catalog.get("bytes")
                  and result_catalog.get("sha256") == digest)
            checks.append(check("material_catalog", "pass" if ok else "fail",
                                "材料カタログのハッシュがマニフェストと一致する" if ok
                                else "材料カタログのハッシュがマニフェストと一致しない（変更された）",
                                m_catalog.get("sha256"), digest))

    if is_assembly_spec(spec) or manifest.get("assembly") is not None:
        if not is_assembly_spec(spec):
            checks.append(check("assembly", "fail",
                                "仕様はアセンブリでないのにマニフェストに assembly の記載がある"))
        else:
            checks += verify_assembly_contents(
                manifest, spec, result, spec_path, materials_path)

    for a in as_list(manifest.get("artifacts")):
        a = as_dict(a)
        cid = f"artifact:{a.get('format')}:{a.get('name')}"
        try:
            path = artifact_path(spec, a.get("format"), a.get("name"), artifacts_dir)
        except InputError as e:
            checks.append(check(cid, "fail", str(e), a.get("sha256"), None))
            continue
        if not path.is_file() or path.is_symlink():
            checks.append(check(cid, "fail", f"生成物が見つからない（またはシンボリックリンク）: {path}",
                                a.get("sha256"), None))
            continue
        digest, size = sha256_file(path)
        ok = digest == a.get("sha256") and size == a.get("bytes")
        checks.append(check(cid, "pass" if ok else "fail",
                            "生成物のハッシュがマニフェストと一致する" if ok
                            else "生成物のハッシュがマニフェストと一致しない（変更された）",
                            a.get("sha256"), digest))
    return checks


def cmd_verify(args):
    manifest = read_json(args.manifest, "マニフェスト")
    spec = read_json(args.spec, "仕様 JSON")
    result = read_json(args.result, "検査結果 JSON")
    # 構造が壊れた入力でも例外で終わらず、fail チェックの結果 JSON を出す。
    # 署名の検証はファイルそのものに対して行うので、構造の壊れと独立に進める。
    problems = structure_problems(manifest, spec, result)
    sig_check, signature = verify_signature(args)
    checks = [sig_check]
    if problems:
        checks.append(check("manifest_structure", "fail",
                            "入力の構造が壊れている: " + "；".join(problems)))
    checks += verify_contents(manifest, spec, result, args.artifacts_dir, args.materials, args.spec)
    statuses = {c["status"] for c in checks}
    verdict = "fail" if "fail" in statuses else "unverified" if "unverified" in statuses else "pass"
    out = {
        "schema": VERIFY_SCHEMA,
        "part": as_dict(manifest).get("part"),
        "manifest_sha256": sha256_file(args.manifest)[0],
        # 照合に使った入力ファイルそのもの（生のバイト列）の SHA-256。表示側（Atelier）は
        # 正規化 JSON を再現せずに、検証後に入力が差し替えられていないかをこれで確かめる。
        "inputs": {
            "spec_file_sha256": sha256_file(args.spec)[0],
            "result_file_sha256": sha256_file(args.result)[0],
        },
        "signature": signature,
        "checks": checks,
        "verified": verdict,
        "identity_note": IDENTITY_NOTE,
    }
    text = json.dumps(out, ensure_ascii=False, sort_keys=True) + "\n"
    if args.report:
        try:
            with open(args.report, "x", encoding="utf-8") as f:
                f.write(text)
        except FileExistsError as e:
            raise InputError(f"レポートの出力先が既にある（上書きしない）: {args.report}") from e
    sys.stdout.write(text)
    return {"pass": 0, "fail": 1, "unverified": 2}[verdict]


def add_time_flags(p):
    p.add_argument("--clock-error")
    p.add_argument("--time-lower")
    p.add_argument("--time-upper")
    p.add_argument("--time-supply")
    p.add_argument("--forge-attest", help="forge-attest の実行ファイル")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sumitsubo 段4: 出所証明（マニフェストの作成・署名・検証）")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("manifest", help="マニフェストを作る")
    p.add_argument("--spec", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--artifacts-dir")
    p.add_argument("--materials", default=str(HERE / "materials" / "catalog.json"),
                   help="材料カタログJSON（既定: materials/catalog.json）")
    p.add_argument("--python", default=os.environ.get("SUMITSUBO_PYTHON") or sys.executable)

    p = sub.add_parser("sign", help="forge-attest でマニフェストに署名する")
    p.add_argument("--manifest", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--trust-bundle", required=True)
    p.add_argument("--revocations", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--source-commit", required=True)
    p.add_argument("--source-repo", default=DEFAULT_SOURCE_REPO)
    p.add_argument("--built-at")
    add_time_flags(p)

    p = sub.add_parser("verify", help="署名とハッシュを検証する")
    p.add_argument("--manifest", required=True)
    p.add_argument("--attest", required=True)
    p.add_argument("--spec", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--trust-bundle", required=True)
    p.add_argument("--revocations", required=True)
    p.add_argument("--lock", required=True)
    p.add_argument("--allowlist", required=True)
    p.add_argument("--policy")
    p.add_argument("--artifacts-dir")
    p.add_argument("--materials", default=str(HERE / "materials" / "catalog.json"),
                   help="材料カタログJSON（既定: materials/catalog.json）")
    p.add_argument("--report")
    add_time_flags(p)

    args = ap.parse_args(argv)
    try:
        return {"manifest": cmd_manifest, "sign": cmd_sign, "verify": cmd_verify}[args.command](args)
    except InputError as e:
        print(f"attest: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
