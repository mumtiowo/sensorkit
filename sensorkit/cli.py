"""Command line for the developer: python -m sensorkit <command>."""

from __future__ import annotations

import argparse
import json
import sys

from .core import calibration, contract, firmware, runner
from .core.config import find_root, load_rig


def _print(data) -> None:
    print(json.dumps(data, indent=2, default=str))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sensorkit", description="SensorKit physical test bench")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("sim", help="start the virtual hardware rig")
    p.add_argument("--port", type=int)
    p = sub.add_parser("dashboard", help="start the browser dashboard")
    p.add_argument("--port", type=int, default=8780)
    sub.add_parser("mcp", help="run the MCP server on stdio (Kiro starts this for you)")

    p = sub.add_parser("contracts", help="list contracts")
    p.add_argument("--app")
    p = sub.add_parser("template", help="draft a contract from an app template")
    p.add_argument("app")
    p.add_argument("template")
    p = sub.add_parser("approve", help="lock a draft contract (developer only)")
    p.add_argument("contract_id")
    p.add_argument("--version", type=int)
    p.add_argument("--by", required=True, help="your name")

    for name in ("compile", "upload"):
        p = sub.add_parser(name, help=f"{name} firmware")
        p.add_argument("app")
        p.add_argument("--target")
        if name == "upload":
            p.add_argument("--port")
    p = sub.add_parser("run", help="run a locked contract")
    p.add_argument("contract_id")
    p.add_argument("--version", type=int)
    p = sub.add_parser("calibrate", help="calibrate a component")
    p.add_argument("app")
    p.add_argument("component")
    for name in ("observe", "stop"):
        p = sub.add_parser(name)
        p.add_argument("app")

    args = parser.parse_args(argv)

    if args.cmd == "mcp":
        from .mcp_server.server import main as mcp_main

        mcp_main()
        return

    root = find_root()
    if args.cmd == "sim":
        from .sim.rig import serve

        server = serve(root, "virtual", args.port)
        print(f"SensorKit virtual rig on http://127.0.0.1:{server.server_address[1]}  (apps: {', '.join(server.rig.devices)})")
        print("Ctrl+C to stop.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return
    if args.cmd == "dashboard":
        from .dashboard.server import serve as serve_dashboard

        server = serve_dashboard(root, args.port)
        print(f"SensorKit dashboard on http://127.0.0.1:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return

    rig = load_rig(root)
    if args.cmd == "contracts":
        _print(contract.list_all(root, args.app))
    elif args.cmd == "template":
        t = contract.load_template(root, args.app, args.template)
        _print(contract.create_draft(root, app=args.app, contract_id=t["contract_id"], title=t["title"],
                                     description=t.get("description", ""), run=t["run"], requirements=t["requirements"]))
    elif args.cmd == "approve":
        c = contract.get(root, args.contract_id, args.version)
        print(json.dumps({"requirements": c["requirements"], "run": c["run"]}, indent=2))
        if input(f"Lock {c['id']} v{c['version']} permanently? [y/N] ").strip().lower() != "y":
            sys.exit("Not locked.")
        locked = contract.lock(root, c["id"], c["version"], args.by)
        print(f"Locked {locked['id']} v{locked['version']} sha256 {locked['lock']['sha256']}")
    elif args.cmd == "compile":
        _print(firmware.compile_firmware(root, args.app, args.target or rig["target"]))
    elif args.cmd == "upload":
        _print(firmware.upload_firmware(root, args.app, args.target or rig["target"], rig, args.port))
    elif args.cmd == "run":
        _print(runner.run_physical_test(root, args.contract_id, args.version))
    elif args.cmd == "calibrate":
        _print(calibration.calibrate_component(root, args.app, args.component))
    elif args.cmd == "observe":
        _print(runner.observe(root, args.app))
    elif args.cmd == "stop":
        _, _, device = runner.device_for(root, args.app)
        _print(device.stop())


if __name__ == "__main__":
    main()
