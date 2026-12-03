"""GenUI DSL 解析与渲染（L0）。

通过 node harness 加载前端 GenUI 运行时，验证 DSL 解析、求值与 HTML 输出。
"""

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = Path(__file__).with_name("genui_harness.cjs")
GENUI_DIR = (
    ROOT / "ui" / "web-minimal" / "plugins" / "builtin" / "builtin-history" / "genui"
)


def _render(source: str, state: dict | None = None) -> str:
    payload = _run({"source": source, "state": state or {}})
    assert "error" not in payload, payload.get("error")
    return payload["html"]


def _run(payload: dict) -> dict:
    node = shutil.which("node")
    assert node, "GenUI DSL 测试需要 node"
    proc = subprocess.run(
        [node, str(HARNESS)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_genui_runtime_files_exist() -> None:
    for name in (
        "core.js",
        "functions.js",
        "render.js",
        "media.js",
        "components-common.js",
        "components-text.js",
        "components-input.js",
        "components-data.js",
        "components-chart.js",
        "components-draw.js",
        "index.js",
        "genui.css",
    ):
        assert (GENUI_DIR / name).is_file(), name


def test_layout_and_inline_markup() -> None:
    html = _render('root = Col([Title("Hello"), Text("**bold** and `code`")], 3)')
    assert 'class="gui-col"' in html
    assert "gap:12px" in html
    assert "Hello" in html
    assert "<strong>bold</strong>" in html
    assert "gui-inline-code" in html


def test_state_variables_and_expressions() -> None:
    html = _render(
        '$name = "Ada"\n$count = 2\n'
        'root = Text("Hi " + $name + " x" + ($count * 3) + ($count > 1 ? "!" : "?"))'
    )
    assert "Hi Ada x6!" in html


def test_each_filter_sort_and_nested_item() -> None:
    source = (
        '$rows = [{name: "A", v: 12}, {name: "B", v: 30}, {name: "C", v: 7}]\n'
        'root = List(@Each(@Sort(@Filter($rows, "v", ">", 10), "v", "desc"), "r", ListItem(r.name, "v=" + r.v)))'
    )
    html = _render(source)
    assert "B" in html and "A" in html
    assert "C" not in html
    assert html.index("B") < html.index("A")
    assert "v=30" in html


def test_table_numbers_align_right() -> None:
    html = _render('root = Table(["Name", "Value"], [["A", 12], ["B", 30]])')
    assert 'class="gui-table"' in html
    assert "<th>Name</th>" in html
    assert '<td class="num">12</td>' in html


def test_chart_renders_svg_series() -> None:
    html = _render(
        '$data = [{m: "Jan", a: 3, b: 5}, {m: "Feb", a: 6, b: 2}]\n'
        'root = Chart("bar", $data, "m", ["a", "b"], "compact", null, true, 200)'
    )
    assert "gui-chart-svg" in html
    assert 'viewBox="0 0 640 200"' in html
    assert "var(--gui-chart-1)" in html
    assert "Jan" in html


def test_pie_chart_and_legend() -> None:
    html = _render(
        'root = Chart("donut", [{k: "A", v: 1}, {k: "B", v: 3}], "k", ["v"])'
    )
    assert "gui-chart-total" in html
    assert "A: 1" in html


def test_bar_chart_has_spring_animation() -> None:
    html = _render(
        '$rows = [{k: "A", v: 2}, {k: "B", v: 4}]\n'
        'root = Chart("bar", $rows, "k", ["v"], "number", null, false, 200)'
    )
    assert "gui-chart-bar" in html
    assert "gui-bar-spring" in html
    assert "--gui-bar-from" in html


def test_combo_chart_renders_bars_and_dual_axis() -> None:
    html = _render(
        '$rows = [{k: "A", bar: -2.2, line: 18}, {k: "B", bar: -1.8, line: 24}]\n'
        'root = ComboChart($rows, "k", ["bar"], ["line"], 240)'
    )
    assert "gui-chart-combo" in html
    assert "gui-chart-bar" in html
    assert "gui-chart-line" in html
    assert "gui-chart-legend" in html
    assert "A" in html and "B" in html


def test_candle_chart_with_moving_average() -> None:
    html = _render(
        '$rows = [{d: "1", o: 10, h: 12, l: 9, c: 11}, {d: "2", o: 11, h: 13, l: 10, c: 12}, '
        '{d: "3", o: 12, h: 14, l: 11, c: 13}]\n'
        'root = CandleChart($rows, "d", "o", "h", "l", "c", [2], 240)'
    )
    assert "gui-chart-candle" in html
    assert "gui-chart-tag" in html
    assert "MA2" in html


def test_range_slider_renders_two_handles() -> None:
    html = _render(
        '$from = 10\n$to = 80\nroot = RangeSlider($from, $to, 0, 100, 1, "区间", "%")'
    )
    assert "gui-range" in html
    assert "gui-range-thumb start" in html
    assert "gui-range-thumb end" in html
    assert "10% – 80%" in html


def test_range_slider_drives_bar_count_via_slice() -> None:
    html = _render(
        '$lo = 0\n$hi = 50\n'
        '$rows = [{k: "1", v: 1}, {k: "2", v: 2}, {k: "3", v: 3}, {k: "4", v: 4}]\n'
        'n = @Count($rows)\n'
        'from = @Min([@Round($lo / 100 * (n - 1)), n - 1])\n'
        'to = @Max([from + 1, @Round($hi / 100 * n)])\n'
        'root = ComboChart(@Slice($rows, from, to), "k", ["v"], [], 200)'
    )
    assert html.count("gui-chart-bar") == 2
    assert ">1<" in html and ">2<" in html
    assert ">3<" not in html


def test_carousel_item_width_accepts_css_length() -> None:
    html = _render('root = Carousel([Text("slide")], "100%")')
    assert "gui-carousel-item" in html
    assert "width:100%" in html
    assert "max-width:100%" in html


def test_object_keys_accept_unquoted_chinese() -> None:
    """中文对象键不加引号也能解析，避免 {名称: ...} 触发词法错误。"""
    html = _render('root = Table(["名称"], [{名称: "平安银行"}])')
    assert "平安银行" in html


def test_stat_card_wraps_stat_in_outline_card() -> None:
    """一排独立指标用 StatCard：每张都有卡片表面，字号固定为 md。"""
    html = _render(
        'root = Grid([StatCard("收盘", "22.37", "+8.07%", "ink", "danger"), '
        'StatCard("市值", "147.6 亿")], 2)'
    )
    assert html.count("gui-card outline") == 2
    assert html.count("gui-stat-value gui-stat-md") == 2
    assert "gui-stat-lg" not in html


def test_line_chart_zooms_via_slice() -> None:
    html = _render(
        '$lo = 0\n$hi = 50\n'
        '$rows = [{d: "A", v: 10}, {d: "B", v: 20}, {d: "C", v: 30}, {d: "D", v: 40}]\n'
        'n = @Count($rows)\n'
        'from = @Min([@Round($lo / 100 * (n - 1)), n - 1])\n'
        'to = @Max([from + 1, @Round($hi / 100 * n)])\n'
        'root = Chart("line", @Slice($rows, from, to), "d", ["v"], "number", null, false, 200)'
    )
    assert html.count("gui-chart-point") == 2
    assert ">A<" in html and ">B<" in html
    assert ">C<" not in html and ">D<" not in html


def test_tabs_render_only_active_content() -> None:
    html = _render(
        '$view = "a"\nroot = Tabs($view, ['
        '{value: "a", label: "视图 A", content: Text("AAA")},'
        '{value: "b", label: "视图 B", content: Text("BBB")}])'
    )
    assert "gui-tabs" in html
    assert "AAA" in html
    assert "BBB" not in html
    assert "gui-seg-indicator" in html


def test_segmented_control_labels_do_not_wrap() -> None:
    """SegmentedControl 的选项保持单行，窄容器改为横向滚动或整行折行。"""
    css = (GENUI_DIR / "genui.css").read_text(encoding="utf-8")
    rule = css.split(".gui-seg {", 1)[1].split("}", 1)[0]
    assert "white-space: nowrap" in rule
    assert "flex: 0 0 auto" in rule


def test_badge_hugs_its_text_instead_of_stretching() -> None:
    """Badge 作为弹性列的子项时不被 stretch 拉成长条，宽度贴合文字。"""
    css = (GENUI_DIR / "genui.css").read_text(encoding="utf-8")
    rule = css.split(".gui-badge {", 1)[1].split("}", 1)[0]
    assert "width: fit-content" in rule
    assert "max-width: 100%" in rule


def test_flashcard_badges_are_centered() -> None:
    """Flashcard 内容整体居中，分类徽章也跟着居中而不是贴左。"""
    css = (GENUI_DIR / "genui.css").read_text(encoding="utf-8")
    rule = css.split(".gui-flashcard-body .gui-badge {", 1)[1].split("}", 1)[0]
    assert "align-self: center" in rule


def test_chart_zoom_binding_slices_rows() -> None:
    """Chart 接收 $lo/$hi 后按窗口截取数据，滚轮与滑条共用同一绑定。"""
    html = _render(
        '$lo = 40\n$hi = 80\n'
        'root = Chart("line", [{d: "a", v: 1}, {d: "b", v: 2}, {d: "c", v: 3}, '
        '{d: "d", v: 4}, {d: "e", v: 5}], "d", ["v"], "number", null, false, 240, $lo, $hi)',
        {"lo": 40, "hi": 80},
    )
    assert html.count('class="gui-chart-point"') == 4
    assert ">a<" not in html


def test_chart_hover_and_wheel_wiring() -> None:
    """图表带悬浮参考线 / 提示卡，并在滚轮时写回缩放绑定。"""
    js = (GENUI_DIR / "components-chart.js").read_text(encoding="utf-8")
    assert "gui-chart-tip" in js
    assert "gui-chart-hover-guide" in js
    assert "addEventListener('wheel'" in js
    assert "chartZoom" in js
    css = (GENUI_DIR / "genui.css").read_text(encoding="utf-8")
    assert ".gui-chart-tip {" in css
    assert ".gui-chart-tip-row" in css
    assert ".gui-chart-hover-guide" in css


def test_candle_chart_accepts_zoom_bindings() -> None:
    """K 线图接收 $lo/$hi 后同样按窗口截取，并带上可交互包装。"""
    html = _render(
        '$lo = 40\n$hi = 80\n'
        'root = CandleChart([{d: "a", o: 1, h: 2, l: 0.5, c: 1.5}, {d: "b", o: 2, h: 3, l: 1.5, c: 2.5}, '
        '{d: "c", o: 3, h: 4, l: 2.5, c: 3.5}, {d: "d", o: 4, h: 5, l: 3.5, c: 4.5}, '
        '{d: "e", o: 5, h: 6, l: 4.5, c: 5.5}], "d", "o", "h", "l", "c", [2], 260, $lo, $hi)',
        {"lo": 40, "hi": 80},
    )
    assert html.count('class="gui-chart-candle"') == 4
    assert "gui-chart-zoomable" in html


def test_combo_chart_accepts_zoom_bindings() -> None:
    html = _render(
        '$lo = 0\n$hi = 100\n'
        'root = ComboChart([{d: "a", bar: 1, line: 2}], "d", ["bar"], ["line"], 240, $lo, $hi)',
        {"lo": 0, "hi": 100},
    )
    assert "gui-chart-combo" in html
    assert "gui-chart-zoomable" in html


def test_pie_slices_are_hoverable() -> None:
    html = _render(
        'root = Chart("donut", [{k: "A", v: 3}, {k: "B", v: 7}], "k", ["v"], "number")'
    )
    assert html.count('data-pie="') == 2
    assert "gui-chart-slice" in html
    js = (GENUI_DIR / "components-chart.js").read_text(encoding="utf-8")
    assert "attachPieInteractions" in js


def test_table_numbers_align_left_with_header() -> None:
    """数字列与表头共用同一条左对齐线。"""
    css = (GENUI_DIR / "genui.css").read_text(encoding="utf-8")
    rule = css.split(".gui-table td.num {", 1)[1].split("}", 1)[0]
    assert "text-align: left" in rule


def test_confetti_has_varied_motion() -> None:
    """彩带带横向漂移与 3D 翻转，尺寸/时长随机。"""
    css = (GENUI_DIR / "genui.css").read_text(encoding="utf-8")
    assert "rotateX" in css
    assert "var(--dx" in css
    js = (GENUI_DIR / "components-draw.js").read_text(encoding="utf-8")
    assert "'--dx'" in js
    assert "'--spin'" in js
    assert "'--flip'" in js


def test_stat_component() -> None:
    html = _render('root = Stat("高", "31.39", "+1.2%", "success", "lg")')
    assert "gui-stat-value" in html
    assert "31.39" in html
    assert "+1.2%" in html


def test_map_projection_route_and_labels() -> None:
    html = _render(
        'root = Map([{label: "Paris", lat: 48.85, lng: 2.35}, {label: "Lyon", lat: 45.76, lng: 4.83}], true)'
    )
    assert "gui-map" in html
    assert "<polyline" in html
    assert "Paris" in html and "Lyon" in html
    assert "gui-map-caption" not in html
    assert "个地点" not in html


def test_form_controls_bind_state() -> None:
    html = _render(
        '$name = "Ada"\n$plan = "pro"\n'
        'root = Form([Input($name, "Name"), Select($plan, [{value: "free", label: "Free"}, '
        '{value: "pro", label: "Pro"}], "Plan"), Checkbox($name, "Agree")])'
    )
    assert 'data-bind="name"' in html
    assert 'value="Ada"' in html
    assert '<option value="pro" selected>Pro</option>' in html
    assert 'type="checkbox"' in html


def test_svg_drawing_components() -> None:
    html = _render(
        'root = Svg([Circle(20, 20, 10, "chart1"), Rect(40, 10, 20, 20, 4, "chart2"), '
        'Line(0, 0, 100, 100, "ink", 3), SvgText("Hi", 10, 60, 12, "ink", "middle")], 120, 80)'
    )
    assert "gui-svg" in html
    assert '<circle cx="20" cy="20" r="10"' in html
    assert '<rect x="40" y="10" width="20" height="20"' in html
    assert 'rx="4"' in html
    assert ">Hi</text>" in html


def test_flashcard_and_html_view() -> None:
    html = _render(
        'root = Col([Flashcard("front", "back", "hint"), HtmlView("<b>ok</b>", 200, "demo")])'
    )
    assert "gui-flashcard" in html
    assert "正面" in html and "背面" in html
    assert 'sandbox="allow-scripts allow-forms"' in html
    assert "&lt;b&gt;ok&lt;/b&gt;" in html


def test_builtin_functions() -> None:
    html = _render(
        '$rows = [{team: "A", score: 1}, {team: "A", score: 3}, {team: "B", score: 2}]\n'
        'root = Col([Text(@Join(@GroupBy($rows, "team", "score", "sum"), "; ")), '
        'Text(@Format(1234.5, "currency", 2, "USD")), Text(@Plural(2, "item")), '
        'Text(@Pad(7, 3)), Text(@FormatDate("2024-03-05", "iso"))])'
    )
    assert "A" in html and "B" in html
    assert "1,234.50" in html
    assert "2 items" in html
    assert "007" in html
    assert "2024-03-05" in html


def test_icons_known_and_fallback() -> None:
    html = _render('root = Row([Icon("map-pin"), Icon("not-a-real-icon")], 2)')
    assert 'data-icon="map-pin"' in html
    assert 'data-icon="not-a-real-icon"' in html
    assert html.count("<svg") == 2


def test_unknown_component_degrades() -> None:
    html = _render('root = TotallyUnknown("x")')
    assert "gui-unknown" in html
    assert "TotallyUnknown" in html


def test_incomplete_statement_is_ignored() -> None:
    html = _render('broken = Col([Title("x")\nroot = Text("ok")')
    assert "ok" in html
    assert "broken" not in html


def test_missing_root_shows_empty_hint() -> None:
    html = _render('a = Title("x")')
    assert "gui-empty" in html


def test_dividers_badges_and_quote() -> None:
    html = _render(
        'root = Col([Badge("new", "success"), Divider(), Quote("stay hungry", "Jobs"), '
        'Link("site", "https://example.com"), Code("print(1)", "python")])'
    )
    assert "gui-badge-success" in html
    assert "gui-divider" in html
    assert "stay hungry" in html
    assert 'href="https://example.com"' in html
    assert "print(1)" in html
    assert "gui-code-copy" in html


def test_conditional_visibility_with_celebration() -> None:
    html = _render(
        '$done = true\nroot = Col([Celebration($done), Text($done ? "完成" : "进行中")])'
    )
    assert "gui-confetti" in html
    assert "完成" in html


KITCHEN_SINK = "\n".join(
    [
        '$q = "hi"',
        "$flag = true",
        '$date = "2024-03-05"',
        '$mode = "a"',
        "$n = 5",
        "$n2 = 9",
        "$secs = 30",
        "root = Col([",
        '  Badge("b"), Box([Text("box")]), Button("go", @ToAssistant("go")), Caption("cap"),',
        '  Card([Text("card")]), Carousel([Text("slide")], 100), Celebration(true),',
        '  Chart("bar", [{k: "A", v: 1}], "k", ["v"]), Checkbox($flag, "check"), Circle(10, 10, 5),',
        '  ComboChart([{k: "A", b: 1, l: 2}], "k", ["b"], ["l"]),',
        '  CandleChart([{d: "1", o: 1, h: 2, l: 0.5, c: 1.5}], "d", "o", "h", "l", "c", [2]),',
        '  Code("let a = 1", "js"), Divider(), DatePicker($date, "date"), Ellipse(20, 20, 10, 6),',
        '  Flashcard("front", "back"), Form([Input($q, "name")]), Grid([Text("grid")], 2),',
        '  HtmlView("<b>x</b>"), Icon("check"), IconButton("check", @ToAssistant("i"), "label"),',
        '  Image("https://example.com/a.png", "alt"), Input($q, "input"), Label("label"),',
        '  Line(0, 0, 10, 10), Link("link", "https://example.com"), List([ListItem("item")]),',
        '  Map([MapMarker("Paris", 48.85, 2.35), MapMarker("Lyon", 45.76, 4.83)], true),',
        '  Markdown("**m**"), Math("x^2"), Path("M0 0 L10 10"), Polygon("0,0 10,0 5,10"),',
        '  Polyline("0,0 5,5"), Popover("tip", Text("content")),',
        '  Pressable([Text("press")], @ToAssistant("p")), Quote("quote"),',
        '  RadioGroup($mode, ["a", "b"], "radio"), Rect(0, 0, 10, 10), Row([Text("row")]),',
        '  SearchImage("cat"), SegmentedControl($mode, ["a", "b"]), Select($mode, ["a", "b"]),',
        '  Slider($n, 0, 10, 1, "n"), Spacer(), RangeSlider($n, $n2, 0, 10, 1, "range"),',
        '  Tabs($mode, [{value: "a", label: "A", content: Text("a")}, {value: "b", label: "B", content: Text("b")}]),',
        '  Stat("标", "值", "增"),',
        '  Svg([G([Circle(5, 5, 2)]), SvgText("t", 0, 10)], 20, 20),',
        '  Table(["h"], [["v"]]), Text("text"), TextArea($q), Timer($secs), Title("title"),',
        '  Audio("/agent_vm/out/voice.mp3", "旁白"), Video("/agent_vm/out/demo.mp4", null, "演示"),',
        '  YouTube("dQw4w9WgXcQ")',
        "], 2)",
    ]
)


def test_every_component_renders_without_error() -> None:
    html = _render(KITCHEN_SINK)
    assert "gui-error" not in html
    assert "gui-unknown" not in html
    for marker in (
        "gui-badge",
        "gui-box",
        "gui-btn",
        "gui-caption",
        "gui-card",
        "gui-carousel",
        "gui-confetti",
        "gui-chart-svg",
        "gui-chart-candle",
        "gui-chart-combo",
        "gui-checkbox",
        "gui-code",
        "gui-divider",
        "gui-flashcard",
        "gui-form",
        "gui-grid",
        "gui-htmlview",
        "gui-icon",
        "gui-icon-btn",
        "gui-image",
        "gui-input",
        "gui-list",
        "gui-map",
        "gui-md",
        "gui-popover",
        "gui-pressable",
        "gui-quote",
        "gui-radio-group",
        "gui-range",
        "gui-segmented",
        "gui-select",
        "gui-slider",
        "gui-spacer",
        "gui-stat",
        "gui-svg",
        "gui-table",
        "gui-tabs",
        "gui-textarea",
        "gui-timer",
        "gui-title",
        "gui-video",
        "gui-audio",
    ):
        assert marker in html, marker


def test_map_accepts_marker_children() -> None:
    html = _render(
        'root = Map([MapMarker("Paris", 48.85, 2.35), MapMarker("Lyon", 45.76, 4.83)], true)'
    )
    assert "Paris" in html and "Lyon" in html
    assert "<polyline" in html
    assert "gui-map-caption" not in html


def test_selected_map_marker_shows_description_detail() -> None:
    html = _render(
        '$spot = "故宫博物院"\n'
        'root = Map([MapMarker("天安门广场", 39.9087, 116.3975, "08:30 看升旗"), '
        'MapMarker("故宫博物院", 39.9163, 116.3972, "提前 7 天预约")], true, $spot, 240)'
    )
    assert "gui-map-detail" in html
    assert "gui-map-detail-title" in html
    assert "gui-map-detail-body" in html
    assert "role=\"button\"" in html


def test_map_without_selection_has_no_detail_card() -> None:
    html = _render(
        'root = Map([MapMarker("Paris", 48.85, 2.35, "Louvre")], true)'
    )
    assert "gui-map" in html
    assert "gui-map-detail" not in html


def test_list_item_marker_keywords_are_not_rendered_as_text() -> None:
    html = _render(
        'root = List([ListItem("博物馆通票", "€90", "none"), ListItem("闭馆日", "周二", "none")], "none")'
    )
    assert "博物馆通票" in html and "闭馆日" in html
    assert ">none<" not in html
    assert "gui-list-item-mark" not in html
    assert "marker-none" in html


def test_list_item_custom_marker_still_renders() -> None:
    html = _render('root = List([ListItem("第一步", "说明", "1")], "none")')
    assert "gui-list-item-mark" in html
    assert ">1<" in html


def test_media_kind_and_local_url_resolution() -> None:
    media = _run(
        {
            "media": [
                "/agent_vm/out/chart.png",
                "C:\\work\\demo.mp3",
                "https://example.com/clip.mp4",
                "/agent_vm/genui/paris.genui",
                "/agent_vm/genui/paris.openui",
                "/agent_vm/genui/paris.purrcat-ui",
                "https://example.com/readme.md",
                "file:///C:/work/voice.ogg",
            ]
        }
    )["media"]
    assert [m["kind"] for m in media] == [
        "image",
        "audio",
        "video",
        "genui",
        "genui",
        "",
        "",
        "audio",
    ]
    assert [m["local"] for m in media] == [
        True,
        True,
        False,
        True,
        True,
        True,
        False,
        True,
    ]
    assert (
        media[0]["url"] == "/api/filesystem/preview?path=%2Fagent_vm%2Fout%2Fchart.png"
    )
    assert media[2]["url"] == "https://example.com/clip.mp4"
    assert "media-image" in media[0]["html"]
    assert "<audio controls" in media[1]["html"]
    assert "<video controls" in media[2]["html"]
    assert 'data-genui-file="/agent_vm/genui/paris.genui"' in media[3]["genui"]


def test_audio_and_video_components() -> None:
    html = _render(
        'root = Col([Audio("/agent_vm/out/voice.mp3", "旁白"), '
        'Video("https://example.com/demo.mp4", null, "演示")])'
    )
    assert "gui-audio" in html
    assert "/api/filesystem/preview?path=%2Fagent_vm%2Fout%2Fvoice.mp3" in html
    assert "gui-media-video" in html
    assert "<video" in html
    assert "https://example.com/demo.mp4" in html


def test_inline_color_markup() -> None:
    html = _render(
        'root = Text("营收 <green>+12%</green>，成本 <red>+3%</red>，'
        '<yellow>注意</yellow>，<danger>**重点**</danger>")'
    )
    assert html.count("gui-inline-color") == 4
    assert "var(--gui-success)" in html
    assert "var(--gui-danger)" in html
    assert "var(--gui-warning)" in html
    assert "<strong>重点</strong>" in html
    assert "<green>" not in html and "<red>" not in html


def test_unknown_inline_tag_stays_literal() -> None:
    html = _render('root = Text("比较 <b>a</b> 与 <red>ok</red>")')
    assert "&lt;b&gt;a&lt;/b&gt;" in html
    assert html.count("gui-inline-color") == 1
    assert "ok" in html
