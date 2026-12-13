#!/bin/sh
# 段1仕様チェッカのテスト。sigil が PATH にある前提（CI では版固定で build する）。
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

sigil check checker.sigil
sigil build --raw-argv checker.sigil main -o "$tmp/checker"
checker="$tmp/checker"

fail_count=0

# 正常系: 終了0、stage1 pass、overall/conformance は unverified（幾何は段2）
out=$("$checker" examples/mounting_bracket.json --require-write step --require-read spec)
echo "$out" | grep -q '"stage1":"pass"'
echo "$out" | grep -q '"overall":"unverified"'
echo "$out" | grep -q '"conformance":"unverified"'
echo "$out" | grep -q '"name":"mounting_bracket"'
# 出力 spec に宣言仕様が完全な形で含まれる（要約で欠けていた項目を含む）
echo "$out" | grep -q '"spec":{"name":"mounting_bracket"'
echo "$out" | grep -q '"units":{"length":"mm","mass":"g","density":"g/cm3","volume":"cm3"}'
echo "$out" | grep -q '"coordinate_system":{"origin":"base_flange_corner","origin_convention":"corner","axes":{"x":"length","y":"width","z":"height"}}'
echo "$out" | grep -q '"mass_max_g":60'
echo "$out" | grep -q '"volume_max_cm3":20'
echo "$out" | grep -q '"clearance":{"keepout_ref":"adjacent_part","keepout_box_mm":{"min_mm":\[0,0,10\],"max_mm":\[80,30,30\]},"min_gap_mm":1.0}'
echo "$out" | grep -q '"manufacturing":{"process":"sheet_metal","rules":{"bend_radius_min_mm":3.0,"bend_radius_min_vs_thickness":">= material.thickness","hole_diameter_min_mm":3.0,"flange_min_mm":10.0,"wall_min_mm":2.0}}'
echo "ok: mounting_bracket"
echo "$out" | grep -q '"part_type":"l_bracket"'

# flat_panel 正常系（段5a）: stage1 pass、part_type が写る
out=$("$checker" examples/cover_plate.json)
echo "$out" | grep -q '"stage1":"pass"'
echo "$out" | grep -q '"part_type":"flat_panel"'
echo "$out" | grep -q '"id":"part_type","status":"pass"'
echo "ok: cover_plate (flat_panel)"

# 幾何公差の正常系（段5d）: stage1 pass、宣言の写しが残る
out=$("$checker" examples/mounting_bracket_geometric.json)
echo "$out" | grep -q '"stage1":"pass"'
echo "$out" | grep -q '"id":"geometric_tolerances","status":"pass"'
echo "$out" | grep -q '"datums":\[{"id":"A","feature":"base.bottom"}'
echo "ok: mounting_bracket_geometric (geometric tolerances)"

# PMI宣言の正常系（段5e）: stage1 pass、pmi宣言の写しが残る
out=$("$checker" examples/mounting_bracket_pmi.json)
echo "$out" | grep -q '"stage1":"pass"'
echo "$out" | grep -q '"id":"pmi","status":"pass"'
echo "$out" | grep -q '"pmi":{}'
echo "ok: mounting_bracket_pmi (AP242 PMI declaration)"

# 切削型の正常系（段5f）: round_flange / stepped_shaft とも stage1 pass
out=$("$checker" examples/round_flange.json)
echo "$out" | grep -q '"stage1":"pass"'
echo "$out" | grep -q '"part_type":"round_flange"'
echo "$out" | grep -q '"id":"holes","status":"pass"'
echo "ok: round_flange (machining flange)"
out=$("$checker" examples/stepped_shaft.json)
echo "$out" | grep -q '"stage1":"pass"'
echo "$out" | grep -q '"part_type":"stepped_shaft"'
echo "$out" | grep -q '"id":"shaft_steps","status":"pass"'
echo "ok: stepped_shaft (machining shaft)"

# 材料カタログ参照（段5b）: --materials で解決し material_catalog/k_factor pass
out=$("$checker" examples/mounting_bracket_catalog.json --materials materials/catalog.json)
echo "$out" | grep -q '"stage1":"pass"'
echo "$out" | grep -q '"id":"material_catalog","status":"pass"'
echo "$out" | grep -q '"id":"k_factor","status":"pass"'
echo "$out" | grep -q '"material_catalog":{"id":"aluminum_5052","version":"1","resolved":true'
echo "ok: mounting_bracket_catalog (material catalog)"

# 原点が中心の正常系: 負座標の穴を弾かず、範囲・端距離検査は unverified 表示
out=$("$checker" examples/center_origin_bracket.json)
echo "$out" | grep -q '"id":"holes","status":"unverified"'
echo "$out" | grep -q '原点が角である規約が確認できないため'
echo "$out" | grep -q '"stage1":"unverified"'
echo "$out" | grep -q '"overall":"unverified"'
echo "$out" | grep -q '"origin_convention":"center"'
echo "$out" | grep -q '"centers_mm":\[\[-30,-10\]'
if echo "$out" | grep -q '"status":"fail"'; then
  echo "NG: center_origin_bracket に fail がある"
  echo "$out"
  exit 1
fi
echo "ok: center_origin_bracket"

# 関係制約を宣言していない数値下限のみ: 板厚未満でも弾かない
out=$("$checker" examples/bend_numeric_only.json)
echo "$out" | grep -q '"id":"manufacturing_rules","status":"pass"'
echo "ok: bend_numeric_only"

# 壊した系: 終了1で、想定 check id が fail
expect_fail() {
  file=$1
  check_id=$2
  shift 2
  set +e
  out=$("$checker" "examples/$file" "$@")
  code=$?
  set -e
  if [ "$code" -ne 1 ]; then
    echo "NG: $file は終了1のはずが $code"
    fail_count=$((fail_count + 1))
    return
  fi
  if ! echo "$out" | grep -q "\"id\":\"$check_id\",\"status\":\"fail\""; then
    echo "NG: $file で $check_id が fail になっていない"
    echo "$out"
    fail_count=$((fail_count + 1))
    return
  fi
  echo "ok: $file ($check_id)"
}

expect_fail invalid_tolerance_lower.json tolerance
expect_fail invalid_tolerance_zero.json tolerance
expect_fail invalid_tolerance_negative.json tolerance
expect_fail invalid_material_missing.json material
expect_fail invalid_thickness_missing.json material
expect_fail invalid_effects_missing.json effects
expect_fail invalid_writes_empty.json effects
expect_fail invalid_units.json units
expect_fail invalid_bend_radius.json manufacturing_rules
expect_fail invalid_rule_unknown_key.json manufacturing_rules
expect_fail invalid_hole_diameter_min.json manufacturing_rules
expect_fail invalid_required_missing.json required_fields
expect_fail invalid_unknown_field.json unknown_fields
expect_fail invalid_type.json types
expect_fail invalid_duplicate_dimension_id.json dimensions
expect_fail invalid_duplicate_hole_id.json holes
expect_fail invalid_process.json manufacturing
expect_fail invalid_write_format.json effects
expect_fail invalid_write_dir.json effects
expect_fail invalid_write_dir_absolute.json effects
expect_fail invalid_clearance_min_gap.json clearance
expect_fail invalid_keepout_box.json clearance
expect_fail invalid_hole_outside.json holes
expect_fail invalid_hole_edge_distance.json holes
expect_fail invalid_hole_crossing_edge.json holes
expect_fail invalid_origin_convention.json required_fields
expect_fail invalid_vs_thickness_no_thickness.json manufacturing_rules
# 段5a: part_type 未指定・未知型・工法不一致・必須寸法id欠落・曲げ規則宣言
expect_fail invalid_part_type_missing.json part_type
expect_fail invalid_part_type_unknown.json part_type
expect_fail invalid_part_type_process.json part_type
expect_fail invalid_flat_panel_missing_width.json part_type
expect_fail invalid_flat_panel_bend_rule.json part_type
# 段5b: カタログ読み取り未宣言（--materials を渡しても宣言が無ければ読まない）
expect_fail invalid_material_catalog_undeclared.json material_catalog --materials materials/catalog.json
expect_fail invalid_geometric_position_mismatch.json geometric_tolerances
expect_fail invalid_geometric_unknown_feature.json geometric_tolerances
# 段5e: pmi未知キー・step書き出し宣言なし
expect_fail invalid_pmi_unknown_key.json pmi
expect_fail invalid_pmi_no_step.json pmi
# 要求効果が宣言に無い
expect_fail mounting_bracket.json required_effects --require-write pdf
expect_fail mounting_bracket.json required_effects --require-read material_data

# 任意項目欠落系: 終了0で、依存する検査が unverified 表示
out=$("$checker" examples/optional_missing.json)
echo "$out" | grep -q '"stage1":"pass"'
for check_id in holes clearance manufacturing_rules mass volume interference; do
  echo "$out" | grep -q "\"id\":\"$check_id\",\"status\":\"unverified\""
done
echo "ok: optional_missing"

# 承認境界系: 終了0で effects_approval が unverified
for file in unverified_machine_send.json unverified_network.json; do
  out=$("$checker" "examples/$file")
  echo "$out" | grep -q '"id":"effects_approval","status":"unverified"'
  echo "ok: $file"
done

if [ "$fail_count" -ne 0 ]; then
  echo "失敗: $fail_count 件"
  exit 1
fi
echo "全テスト合格"
