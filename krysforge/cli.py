"""命令行入口：模板工坊、ZIP 导入/导出、安装与自检。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import (APP_TITLE, APP_VERSION, add_recent, load_settings,
                     save_settings, user_templates_dir)


def _print(message: str = "") -> None:
    try:
        print(message)
    except UnicodeEncodeError:
        try:
            sys.stdout.buffer.write(message.encode("utf-8", "replace") + b"\n")
            sys.stdout.buffer.flush()
        except (AttributeError, OSError):
            pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="krysforge",
        description=f"{APP_TITLE} {APP_VERSION} — 为 KrystallizeD Audio 制作和分发模板",
    )
    parser.add_argument("--version", action="version", version=APP_VERSION)
    commands = parser.add_subparsers(dest="command")

    studio = commands.add_parser("studio", aliases=["gui"], help="打开模板工坊")
    commands.add_parser("importer", help="打开独立的 ZIP 模板包导入器")
    studio.add_argument("template", nargs="?", type=Path, help="启动时打开的模板 JSON")
    studio.add_argument("--embed-handle", type=int, default=0,
                        help="Windows 父窗口句柄；设置后嵌入主编辑器")
    studio.add_argument("--starter", choices=["prism", "sugar", "noir", "legacy",
                                              "eclipse", "mix", "blank"],
                        help="启动时载入的模板起点")

    imp = commands.add_parser("import", aliases=["import-pack"], help="导入 ZIP 模板包")
    imp.add_argument("pack", type=Path)
    imp.add_argument("--target", type=Path, help="安装目录，默认为 KrystallizeD 的模板目录")
    imp.add_argument("--replace", action="store_true", help="覆盖同名模板")
    imp.add_argument("--workspace", action="store_true", help="安装到 KrysForge 工作区")
    imp.add_argument("--open", action="store_true", help="安装后用工坊打开")
    imp.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    exp = commands.add_parser("export", help="把模板 JSON 打包为 ZIP")
    exp.add_argument("template", type=Path)
    exp.add_argument("output", type=Path)
    exp.add_argument("--name", help="模板名，默认使用文件名")
    exp.add_argument("--author", default="")
    exp.add_argument("--description", default="")
    exp.add_argument("--version", dest="pack_version", default="1.0.0")
    exp.add_argument("--tag", action="append", default=[])
    exp.add_argument("--preview-time", type=float, default=4.0,
                     help="预览图截取时间（秒）")

    ins = commands.add_parser("install", help="安装单个模板 JSON 到 KrystallizeD")
    ins.add_argument("template", type=Path)
    ins.add_argument("--target", type=Path)
    ins.add_argument("--replace", action="store_true")

    lst = commands.add_parser("list", help="列出已安装模板")
    lst.add_argument("--target", type=Path)
    lst.add_argument("--json", action="store_true")

    rm = commands.add_parser("uninstall", help="卸载模板")
    rm.add_argument("name", help="模板名或 JSON 路径")
    rm.add_argument("--target", type=Path)

    inspect = commands.add_parser("inspect", help="查看 ZIP 模板包信息")
    inspect.add_argument("pack", type=Path)
    inspect.add_argument("--json", action="store_true")

    preview = commands.add_parser("preview", help="用原版内核渲染一张模板预览图")
    preview.add_argument("template", type=Path)
    preview.add_argument("output", type=Path)
    preview.add_argument("--at", type=float, default=4.0)
    preview.add_argument("--width", type=int, default=1280)
    preview.add_argument("--height", type=int, default=720)

    doctor = commands.add_parser("doctor", help="检查运行环境与路径")

    bridge = commands.add_parser("bridge", help="启动原版编辑器并加入 ZIP 导入菜单（需要 PySide6）")
    bridge.add_argument("template", nargs="?", type=Path)

    commands.add_parser("samples", help="在 samples/ 生成示例模板包")
    return parser


def _target(args) -> Path:
    settings = load_settings()
    if getattr(args, "target", None):
        return Path(args.target)
    if getattr(args, "workspace", False):
        from .pack import default_workspace_dir

        return default_workspace_dir()
    return settings.resolved_templates()


def _engine():
    from .compat import load_engine

    return load_engine()


def _install_result_payload(result) -> dict:
    return {
        "name": result.name,
        "slug": result.slug,
        "json": str(result.json_path),
        "assets": str(result.assets_dir) if result.assets_dir else "",
        "preview": str(result.preview_path) if result.preview_path else "",
        "replaced": result.replaced,
        "warnings": list(result.warnings),
    }


def _run(args) -> int:
    command = args.command
    if command == "importer":
        from .importer import launch as importer_launch

        return importer_launch()

    if command in (None, "studio", "gui"):
        from .ui.app import launch

        launch(getattr(args, "template", None),
               embed_handle=getattr(args, "embed_handle", 0) or 0,
               starter=getattr(args, "starter", None))
        return 0

    if command in ("import", "import-pack"):
        from . import pack

        target = _target(args)
        result = pack.install_pack(args.pack, target, replace=args.replace)
        payload = _install_result_payload(result)
        if args.json:
            _print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            _print(f"已安装：{payload['name']}")
            _print(f"模板文件：{payload['json']}")
            if payload["assets"]:
                _print(f"素材目录：{payload['assets']}")
            if payload["preview"]:
                _print(f"预览图：{payload['preview']}")
            for warning in payload["warnings"]:
                _print(f"提示：{warning}")
            _print("打开 KrystallizeD Audio，在“模板库 → 我的模板”中即可看到它。")
        if args.open:
            from .ui.app import launch

            launch(result.json_path)
        return 0

    if command == "export":
        from . import pack as pack_mod

        engine = _engine()
        layout = engine.load_layout(args.template)
        output = pack_mod.export_pack(
            layout, args.output, engine,
            name=args.name or args.template.stem,
            author=args.author, description=args.description,
            version=args.pack_version, tags=args.tag,
            preview_time=args.preview_time)
        _print(str(output))
        return 0

    if command == "install":
        from .pack import install_template_json

        result = install_template_json(args.template, _target(args), replace=args.replace)
        _print(json.dumps(_install_result_payload(result), ensure_ascii=False, indent=2))
        return 0

    if command == "list":
        from .pack import scan_templates

        items = scan_templates(_target(args))
        if args.json:
            _print(json.dumps([{**item, "json": str(item["json"]),
                                "preview": str(item["preview"]) if item["preview"] else ""}
                               for item in items], ensure_ascii=False, indent=2))
        else:
            if not items:
                _print("模板目录中还没有模板。")
            for item in items:
                mark = "●" if item["preview"] else "○"
                _print(f"{mark} {item['name']}  {item['json']}")
        return 0

    if command == "uninstall":
        from .pack import uninstall

        ok = uninstall(args.name, _target(args))
        _print("已卸载。" if ok else "没有找到可卸载的模板。")
        return 0 if ok else 1

    if command == "inspect":
        from .pack import inspect_pack

        summary = inspect_pack(args.pack)
        data = {
            "name": summary.name,
            "version": summary.version,
            "author": summary.author,
            "description": summary.description,
            "tags": summary.tags,
            "layers": summary.layer_count,
            "native": summary.native_count,
            "assets": summary.asset_count,
            "legacy": summary.legacy,
            "warnings": summary.warnings,
        }
        if args.json:
            _print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            _print(f"名称：{summary.name} {summary.version}")
            if summary.author:
                _print(f"作者：{summary.author}")
            if summary.description:
                _print(f"说明：{summary.description}")
            _print(f"图层：{summary.layer_count}（原生 {summary.native_count}）")
            _print(f"素材：{summary.asset_count}")
            for warning in summary.warnings:
                _print(f"提示：{warning}")
        return 0

    if command == "preview":
        from .renderer import PreviewSession

        engine = _engine()
        layout = engine.load_layout(args.template)
        session = PreviewSession(engine, layout, size=(960, 540))
        try:
            image = session.render_size(args.at, (args.width, args.height))
            args.output.parent.mkdir(parents=True, exist_ok=True)
            image.save(args.output)
        finally:
            session.close()
        _print(str(args.output))
        return 0

    if command == "doctor":
        from .compat import probe_environment
        from .config import config_path, find_project

        info = probe_environment()
        settings = load_settings()
        templates = settings.resolved_templates()
        _print(f"{APP_TITLE} {APP_VERSION}")
        _print(f"Python：{info.get('python')}")
        _print(f"OpenCV：{info.get('cv2') or '未安装'}")
        _print(f"KrystallizeD 源码：{find_project(settings.project_dir) or '未找到'}")
        _print(f"模板目录：{templates}")
        _print(f"配置文件：{config_path()}")
        writable = True
        try:
            templates.mkdir(parents=True, exist_ok=True)
            probe = templates / ".krysforge-write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError:
            writable = False
        _print(f"模板目录可写：{'是' if writable else '否'}")
        if info.get("error"):
            _print(f"问题：{info['error']}")
            return 1
        return 0

    if command == "samples":
        from .samples import generate_samples

        paths = generate_samples()
        for path in paths:
            _print(str(path))
        return 0

    if command == "bridge":
        from .bridge import launch as bridge_launch

        return bridge_launch(getattr(args, "template", None))

    _parser().print_help()
    return 2


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure") and not stream.isatty():
                try:
                    stream.reconfigure(encoding="utf-8")
                except Exception:
                    pass
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except KeyboardInterrupt:
        _print("\n已取消。")
        return 130
    except Exception as exc:
        from .compat import EngineUnavailable

        if isinstance(exc, EngineUnavailable):
            _print(f"环境未就绪：\n{exc}")
        else:
            _print(f"错误：{exc}")
        if "--debug" in (argv or sys.argv):
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())

