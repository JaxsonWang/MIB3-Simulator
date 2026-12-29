"""生成本地可查看的验收记录，分别统计交互成功、页面可见、不可用和未覆盖"""

from collections import Counter
from html import escape
import json
from pathlib import Path

STATUS = {
    "ok": "页面可见", "blank": "空白", "loading": "仍在加载", "unavailable": "功能不可用",
    "error": "异常", "unresponsive": "点击无变化", "uncovered": "未覆盖",
    "skipped": "已跳过", "duplicate": "重复页面",
}
FAILURES = {"blank", "error", "unresponsive"}
STYLE = """
:root { color-scheme: dark; font: 15px/1.65 system-ui, sans-serif; color: #e9edf4; background: #11151b }
body { max-width: 1180px; margin: auto; padding: 30px 4vw 60px }
h1 { margin: 0; font-size: 28px } h2 { margin: 26px 0 8px }
a { color: #8acaff; text-underline-offset: 3px } p { margin: 8px 0; color: #b2bcc9 }
section, details { border: 1px solid #333e4a; border-radius: 8px; background: #191f27; margin: 10px 0 }
section { padding: 12px 18px } details { overflow-wrap: anywhere }
summary { cursor: pointer; padding: 12px 16px }
details > div { border-top: 1px solid #303945; padding: 12px 16px }
b { color: #87e0b5; font-weight: 550 } .warn { color: #f2c677 } .fail { color: #ff9289 }
nav { display: flex; gap: 18px; flex-wrap: wrap } code { color: #a9c0d7 }
img { width: 100%; max-width: 720px; display: block; margin: 10px 0 }
"""


def evidence(check):
    label = escape(check.get("title") or "")
    link = check.get("screenshot")
    body = escape(check.get("text") or "").replace("\n", " · ")
    lines = [f"<div><strong>{label}</strong>"]
    if link:
        path = escape(link)
        lines.append(f' <a href="{path}">查看截图</a>')
        lines.append(f'<a href="{path}"><img src="{path}" loading="lazy" alt="{label} 截图"></a>')
    if body:
        lines.append(f"<p>{body}</p>")
    if check.get("expected"):
        expected = escape("、".join(check["expected"]))
        actual = escape("、".join(check["observed"]))
        lines.append(f"<p>预期入口 {expected} ｜ 实际入口 {actual}</p>")
    if check.get("entries"):
        lines.append(f"<p>发现入口 {escape('、'.join(check['entries']))}</p>")
    if check.get("url"):
        lines.append(f"<code>{escape(check['url'])}</code>")
    if check.get("reason"):
        lines.append(f"<p>{escape(check['reason'])}</p>")
    return "".join(lines) + "</div>"


def problems(item):
    return "".join(f'<div class="fail">{escape(reason)}</div>' for reason in item["errors"]) + (
        evidence(item) if item.get("screenshot") else ""
    )


def matrix_status(item):
    """完整完成交互但缺少展示素材时，保留失败证据并单列资源问题"""
    errors = item["errors"]
    if not errors:
        return "ok"
    if (item["checks"] and item["checks"][-1]["title"] == "设置"
            and all(e.startswith("HTTP 404 /") and e.endswith((".webp", ".webm", ".svg", ".png")) for e in errors)):
        return "missing_resources"
    return "error"


def write_report(output: Path, summary: dict) -> int:
    """返回 1 表示检查失败，功能不可用、持续加载或未覆盖单独列出"""
    results = summary["results"]
    matrix = sorted((r for r in results if r["kind"] == "matrix"), key=lambda r: r["id"])
    menus = [r for r in results if r["kind"] == "menus"]
    totals = Counter(c["status"] for item in menus for c in item["checks"])
    for item in matrix:
        item["status"] = matrix_status(item)
    missing = sum(item["status"] == "missing_resources" for item in matrix)
    passed = sum(item["status"] == "ok" for item in matrix)
    interactive = passed + missing
    failed = any(item["status"] != "ok" for item in results) or any(totals[k] for k in FAILURES)
    summary["totals"] = {
        "models": len(matrix), "passed_models": passed, "interaction_passed": interactive,
        "missing_resources": missing, "menu_status": dict(totals)
    }
    chunks = [
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>MIB3 离线验收报告</title>', f"<style>{STYLE}</style><body>",
        "<h1>MIB3 离线验收报告</h1>",
        f"<p>{escape(summary['release'])} ｜ 槽位 {escape(summary['slot'])} ｜ "
        f"{escape(summary['browser'])} {escape(summary.get('browser_version', ''))}</p>",
        '<nav><a href="report.json">原始 JSON</a>',
    ]
    if matrix:
        chunks.append(f'<a href="#matrix">车型交互通过 {interactive} / {len(matrix)}，其中 {missing} 项缺少素材</a>')
    for group in menus:
        chunks.append(f'<a href="#{group["id"]}">{escape(group["label"])}菜单</a>')
    chunks.append("</nav>")
    if matrix:
        chunks.append('<h2 id="matrix">车型交互</h2><p>查看各车型主屏、车辆及设置首屏、驾驶模式详情与动态模式回读，点击条目展开截图</p>')
        for item in sorted(matrix, key=lambda r: r["status"] == "ok"):
            badge = {
                "ok": "<b>通过</b>",
                "missing_resources": '<b class="warn">交互通过，缺少素材</b>',
                "error": '<b class="fail">失败</b>'
            }[item["status"]]
            chunks.append(f'<details><summary>{badge}　{escape(item["label"])} · {item["power"].upper()}</summary>')
            chunks.append(problems(item))
            chunks.extend(evidence(check) for check in item["checks"])
            chunks.append("</details>")
    if menus:
        chunks.append(f'<h2>多级菜单</h2><section>深度上限 {summary["max_depth"]} ｜ ' +
                      " ｜ ".join(f"{label} {totals[key]}" for key, label in STATUS.items()) + "</section>")
        chunks.append("<p>页面可见只表示到达并读取了界面，未验证全部控件或真实服务，"
                      "燃油场景按入口遍历，其他场景重点检查动力或 RS 专属路径</p>")
        for group in menus:
            chunks.append(f'<h2 id="{group["id"]}">{escape(group["label"])} · {len(group["checks"])} 条路径</h2>')
            chunks.append(problems(group))
            for check in group["checks"]:
                state = check["status"]
                style = "fail" if state in FAILURES else "" if state == "ok" else "warn"
                route = escape(" → ".join(check["path"]) or "主屏")
                chunks.append(f'<details><summary><b class="{style}">{STATUS[state]}</b>　{route}</summary>')
                chunks.append(evidence(check))
                chunks.append("</details>")
    (output / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "report.html").write_text("\n".join(chunks) + "</body></html>", encoding="utf-8")
    if matrix:
        print(f"车型交互通过 {interactive}/{len(matrix)}，其中 {missing} 项缺少素材")
    if menus:
        print("菜单状态 " + "，".join(f"{STATUS[key]} {value}" for key, value in totals.items()))
    print(f"报告 {output / 'report.html'}")
    return int(failed)
