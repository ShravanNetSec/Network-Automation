"""``netlab``: build and run multi-vendor network labs on this PC.

    netlab doctor                      check WSL2, KVM, Docker, containerlab, vrnetlab
    netlab catalog                     devices you can use
    netlab images                      which vendor images are ready
    netlab image-build DEVICE [FILE]   turn a downloaded vendor file into an image
    netlab labs                        built-in lab profiles and their RAM
    netlab plan LAB                    validate + RAM check + write files, no deploy
    netlab deploy LAB                  plan, then start it with containerlab
    netlab status LAB | destroy LAB
    netlab portal                      web portal: design, deploy, consoles (127.0.0.1:8080)

LAB is a built-in profile name (``campus``) or a path to your own lab YAML.
Works from Windows (commands go through WSL2) and from inside WSL/Linux.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from netauto_common.exit_codes import ExitCode

from . import host, images, lifecycle
from .lifecycle import HOME_ENV, repo_root, state_dir
from .models import Catalog, builtin_labs_dir, load_catalog, load_lab, resolve_lab
from .plan import DEFAULT_RESERVE_MB, Plan, PlanError, summary_rows

__all__ = ["HOME_ENV", "main", "repo_root", "state_dir"]


def table(rows: Sequence[Sequence[str]], header: Sequence[str]) -> str:
    widths = [max(len(str(x)) for x in col) for col in zip(header, *rows, strict=False)]
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    lines = [fmt.format(*header), fmt.format(*("-" * w for w in widths))]
    lines += [fmt.format(*(str(c) for c in r)) for r in rows]
    return "\n".join(line.rstrip() for line in lines)


def _gb(mb: int | None) -> str:
    return "?" if mb is None else f"{mb / 1024:.1f} GB"


# ------------------------------------------------------------------ commands


def cmd_catalog(cat: Catalog, _: argparse.Namespace) -> int:
    rows = [
        (i, d.title, f"{d.ram_mb} MB", "KVM VM" if d.uses_kvm else "container", d.build.method)
        for i, d in sorted(cat.devices.items(), key=lambda t: (t[1].vendor, t[0]))
    ]
    print(table(rows, ["device", "what", "RAM", "runs as", "image source"]))
    if cat.planned:
        print("\nPlanned, not deployable yet:")
        for i, p in cat.planned.items():
            print(f"  {i:<20} {p.title}: {p.reason}")
    return ExitCode.OK


def cmd_images(cat: Catalog, _: argparse.Namespace) -> int:
    local = host.local_images()
    resolved = images.resolve_all(cat, local, images.load_overrides(state_dir()))
    rows = []
    missing = []
    for i, d in sorted(cat.devices.items()):
        img = resolved[i]
        if img in local:
            status = "ready"
        elif d.build.method == "pull":
            status = "pulled on deploy"
        else:
            status = "MISSING"
            missing.append((i, d.get_image))
        rows.append((i, img, status))
    print(table(rows, ["device", "image", "status"]))
    if missing:
        print("\nHow to get the missing ones:")
        for i, how in missing:
            print(f"  {i}: {how}")
    return ExitCode.OK


def cmd_image_build(cat: Catalog, a: argparse.Namespace) -> int:
    dev = cat.get(a.device)
    root = repo_root() or Path.cwd()
    image = images.build(a.device, dev, Path(a.file) if a.file else None, root, state_dir())
    print(f"built {image} for {a.device}")
    return ExitCode.OK


def cmd_labs(cat: Catalog, _: argparse.Namespace) -> int:
    rows = []
    for p in sorted(builtin_labs_dir().glob("*.yml")):
        lab = load_lab(p)
        devs = [cat.devices.get(n.device) for n in lab.nodes.values()]
        ram = sum(d.ram_mb for d in devs if d)
        kvm = sum(1 for d in devs if d and d.uses_kvm)
        rows.append((lab.name, str(len(lab.nodes)), _gb(ram), str(kvm), lab.description))
    print(table(rows, ["lab", "nodes", "RAM", "KVM VMs", "description"]))
    return ExitCode.OK


def _build_plan(cat: Catalog, a: argparse.Namespace, *, need_host: bool) -> lifecycle.PlanResult:
    res = lifecycle.build_plan(
        cat,
        resolve_lab(a.lab),
        budget_mb=a.budget_mb,
        reserve_mb=a.reserve_mb,
        need_host=need_host,
    )
    if res.note:
        print(f"note: {res.note}")
    return res


def _print_plan(plan: Plan) -> None:
    print(f"lab {plan.lab.name}: {plan.lab.description}".rstrip(": "))
    print(table(summary_rows(plan), ["node", "device", "mgmt IP", "RAM", "image"]))
    b = plan.budget
    print(
        f"\nRAM: needs {_gb(b.required_mb)}, free for labs {_gb(b.available_mb)}"
        f" -> {'OK' if b.fits else 'DOES NOT FIT'}"
    )
    for w in b.warnings:
        print(f"warning: {w}")


def cmd_plan(cat: Catalog, a: argparse.Namespace) -> int:
    res = _build_plan(cat, a, need_host=False)
    _print_plan(res.plan)
    lab_dir = lifecycle.write_lab_files(res.plan)
    print(f"\nfiles written to {lab_dir}")
    for m in lifecycle.missing_images(res.plan, res.local_images) if res.local_images else []:
        print(f"missing image for {m.device} ({m.image}): {m.how}")
    return ExitCode.OK if res.plan.budget.fits else ExitCode.PRECHECK_FAILED


def cmd_deploy(cat: Catalog, a: argparse.Namespace) -> int:
    res = _build_plan(cat, a, need_host=True)
    plan = res.plan
    _print_plan(plan)
    missing = lifecycle.missing_images(plan, res.local_images)
    if missing:
        print("\ncannot deploy, these images are not built yet:")
        for m in missing:
            print(f"  {m.device} ({m.image})\n    {m.how}")
        return ExitCode.PRECHECK_FAILED
    if not plan.budget.fits and not a.force:
        print("\nrefusing to deploy: not enough RAM (use --force to try anyway)")
        return ExitCode.PRECHECK_FAILED
    topo = host.to_linux_path(lifecycle.topology_path(plan.lab))
    extra = " --reconfigure" if a.reconfigure else ""
    print(f"\n+ containerlab deploy -t {topo}{extra}", flush=True)
    lab_dir = lifecycle.deploy(plan, reconfigure=a.reconfigure)
    print(f"\nlab {plan.lab.name} is up. Inventory: {lab_dir / 'inventory'}")
    if plan.budget.kvm_nodes:
        print(
            "KVM devices keep booting after deploy returns (5-15 min). Watch with:\n"
            f"  netlab status {a.lab}     or     docker logs -f clab-{plan.lab.name}-<node>"
        )
    return ExitCode.OK


def cmd_status(_: Catalog, a: argparse.Namespace) -> int:
    lifecycle.status(resolve_lab(a.lab))
    return ExitCode.OK


def cmd_destroy(_: Catalog, a: argparse.Namespace) -> int:
    lifecycle.destroy(resolve_lab(a.lab))
    return ExitCode.OK


def cmd_portal(_: Catalog, a: argparse.Namespace) -> int:
    from .portal.server import serve  # imported here: the CLI works without the portal

    serve(port=a.port, open_browser=not a.no_browser)
    return ExitCode.OK


def cmd_doctor(_: Catalog, __: argparse.Namespace) -> int:
    checks: list[tuple[str, str, str]] = []

    def add(name: str, ok: bool | None, detail: str) -> None:
        checks.append((name, {True: "PASS", False: "FAIL", None: "WARN"}[ok], detail))

    if host.on_windows():
        try:
            host.run(["true"], root=False, timeout=120)
            add("WSL2 distro", True, host.distro())
        except host.HostError as exc:
            add("WSL2 distro", False, f"{host.distro()}: {exc} (set {host.DISTRO_ENV})")
            print(table(checks, ["check", "result", "detail"]))
            return ExitCode.PRECHECK_FAILED
    kvm_script = host.to_linux_path(Path(__file__).with_name("kvmcheck.py"))
    res = host.run(["python3", kvm_script], check=False, timeout=60)
    add("KVM guest run", res.code == 0, (res.out or res.err).strip())
    mem = host.run(["cat", "/proc/meminfo"], root=False, check=False).out
    total = next((int(x.split()[1]) // 1024 for x in mem.splitlines() if "MemTotal" in x), 0)
    low = total < 10_000
    hint = "; raise memory= in %UserProfile%\\.wslconfig (setup-host.ps1)" if low else ""
    add("Lab host RAM", None if low else True, f"{_gb(total)} total{hint}")
    res = host.run(["docker", "info", "--format", "{{.OperatingSystem}}"], check=False)
    if res.code != 0:
        add("Docker Engine", False, "not reachable; run shared/lab/netlab/setup-wsl.sh")
    elif "Docker Desktop" in res.out:
        add(
            "Docker Engine",
            None,
            "this is Docker Desktop's engine; containerlab needs Docker Engine installed in "
            "the distro (setup-wsl.sh), and Desktop's WSL integration off for it",
        )
    else:
        add("Docker Engine", True, res.out.strip())
    res = host.run(["containerlab", "version", "--short"], check=False)
    if res.code != 0:
        res = host.run(["containerlab", "version"], check=False)
    add(
        "containerlab",
        res.code == 0,
        res.out.strip().splitlines()[0] if res.code == 0 and res.out.strip() else "not installed",
    )
    res = host.sh(f"test -d {host.vrnetlab_dir()}/cisco", check=False)
    add("vrnetlab", res.code == 0, host.vrnetlab_dir() if res.code == 0 else "not cloned")
    print(table(checks, ["check", "result", "detail"]))
    return ExitCode.OK if all(c[1] != "FAIL" for c in checks) else ExitCode.PRECHECK_FAILED


# ------------------------------------------------------------------ entry point


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="netlab", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="check WSL2, KVM, Docker, containerlab, vrnetlab")
    sub.add_parser("catalog", help="list devices")
    sub.add_parser("images", help="show which images are ready")
    ib = sub.add_parser("image-build", help="build an image from a downloaded vendor file")
    ib.add_argument("device")
    ib.add_argument("file", nargs="?", help="downloaded vendor file (not needed for repo images)")
    sub.add_parser("labs", help="list built-in lab profiles")
    for name, helptext in (("plan", "validate and write files"), ("deploy", "start a lab")):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("lab", help="profile name or path to a lab YAML")
        sp.add_argument("--budget-mb", type=int, help="override free RAM detection")
        sp.add_argument("--reserve-mb", type=int, default=DEFAULT_RESERVE_MB)
        if name == "deploy":
            sp.add_argument("--force", action="store_true", help="deploy even if RAM is short")
            sp.add_argument("--reconfigure", action="store_true", help="redeploy from scratch")
    for name in ("status", "destroy"):
        sub.add_parser(name, help=f"{name} a deployed lab").add_argument("lab")
    pp = sub.add_parser("portal", help="open the web portal on http://127.0.0.1:PORT")
    pp.add_argument("--port", type=int, default=8080)
    pp.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    return p


COMMANDS = {
    "doctor": cmd_doctor,
    "catalog": cmd_catalog,
    "images": cmd_images,
    "image-build": cmd_image_build,
    "labs": cmd_labs,
    "plan": cmd_plan,
    "deploy": cmd_deploy,
    "status": cmd_status,
    "destroy": cmd_destroy,
    "portal": cmd_portal,
}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(COMMANDS[args.command](load_catalog(), args))
    except (PlanError, KeyError, FileNotFoundError, ValueError) as exc:
        msg = exc.args[0] if isinstance(exc, KeyError) else str(exc)
        print(f"error: {msg}", file=sys.stderr)
        return int(ExitCode.CONFIG_ERROR)
    except host.HostError as exc:
        print(f"error: {exc}\nrun `netlab doctor` to check the lab host", file=sys.stderr)
        return int(ExitCode.PRECHECK_FAILED)


if __name__ == "__main__":
    raise SystemExit(main())
