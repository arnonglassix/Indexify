#!/usr/bin/env python
"""HOLYCOW INDEX 2.0 - Master Cross-Platform Installer & Uninstaller Wizard."""

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

BANNER = r"""
  __  __  ____  _ __     ______ ____ _          __  __ _____  ______ _  __
 | |  | |/ __ \| |\ \   / / ___/ __ \ \        / / |  \/  |  _ \|  _ \ |/ /
 | |__| | |  | | | \ \_/ / |  | |  | \ \  /\  / /  | \  / | |_) | |_) | ' / 
 |  __  | |  | | |  \   /| |  | |  | |\ \/  \/ /   | |\/| |  __/|  __/|  <  
 | |  | | |__| | |___| | | |__| |__| | \  /\  /    | |  | | |   | |   | . \ 
 |_|  |_|\____/|______|_|  \___\____/   \/  \/     |_|  |_|_|   |_|   |_|\_\
 
 🐮 HOLYCOW INDEX 2.0 - Enterprise Deployment & Management Wizard
 =========================================================================
"""


def print_banner():
    print(BANNER)


def run_cmd(cmd, cwd=None, exit_on_error=True):
    """Run shell command and stream output."""
    print(f"➜ Executing: {' '.join(cmd) if isinstance(cmd, list) else cmd}")
    try:
        res = subprocess.run(cmd, cwd=cwd or str(PROJECT_ROOT), shell=isinstance(cmd, str), check=True)
        return res.returncode == 0
    except subprocess.CalledProcessError as exc:
        print(f"❌ Command failed with error code {exc.returncode}")
        if exit_on_error:
            sys.exit(exc.returncode)
        return False


def check_prerequisites():
    """Verify system requirements."""
    print("\n🔍 Step 1/6: Checking System Prerequisites...")
    python_ver = sys.version_info
    print(f"  • Python Version: {python_ver.major}.{python_ver.minor}.{python_ver.micro} (Required: 3.10+)")
    if python_ver < (3, 10):
        print("❌ Error: Python 3.10 or newer is required to run HOLYCOW INDEX.")
        sys.exit(1)

    # Check Docker (optional but recommended)
    docker_ok = shutil.which("docker") is not None
    print(f"  • Docker Installed: {'✅ Yes' if docker_ok else '⚠️ No (Local Python mode will be used)'}")

    # Check Node / npm (optional for building admin portal)
    npm_ok = shutil.which("npm") is not None
    print(f"  • Node.js / NPM Installed: {'✅ Yes' if npm_ok else '⚠️ No'}")

    return {"docker": docker_ok, "npm": npm_ok}


def setup_env_file():
    """Create .env if not present."""
    print("\n⚙️ Step 2/6: Configuring Environment Variables (.env)...")
    env_path = PROJECT_ROOT / ".env"
    env_example = PROJECT_ROOT / ".env.example"

    if not env_path.exists():
        if env_example.exists():
            shutil.copy(env_example, env_path)
            print("  • Created .env from .env.example with default enterprise settings.")
        else:
            default_env = """# HOLYCOW INDEX 2.0 Environment Configuration
POSTGRES_URI=postgresql://holycow:holycow_secure_password@localhost:5432/holycow_index
RETRIEVAL_API_KEY=holycow-sec-key-2026
REQUIRE_API_KEY=false
OUT_ROOT=out_catalogs
STATE_ROOT=state
HOST=0.0.0.0
PORT=8777
"""
            env_path.write_text(default_env, encoding="utf-8")
            print("  • Generated new .env configuration file.")
    else:
        print("  • Existing .env file found. Preserving current configuration.")


def install_dependencies():
    """Install Python packages."""
    print("\n📦 Step 3/6: Installing Python Core & MCP Dependencies...")
    pip_cmd = [sys.executable, "-m", "pip", "install", "--upgrade", "pip"]
    run_cmd(pip_cmd, exit_on_error=False)

    install_cmd = [
        sys.executable, "-m", "pip", "install",
        "-r", "requirements.txt",
        "-r", "requirements-retrieval.txt",
        "mcp", "psycopg[binary]", "pgvector", "pypdf", "httpx", "uvicorn[standard]"
    ]
    run_cmd(install_cmd)
    print("  ✅ Python dependencies installed successfully.")


def build_admin_portal(has_npm):
    """Build the React Admin Portal."""
    print("\n🖥️ Step 4/6: Building React Admin Portal (HOLYCOW UI)...")
    portal_dir = PROJECT_ROOT / "scripts" / "admin-portal"
    dist_dir = portal_dir / "dist"

    if has_npm and portal_dir.exists():
        print("  • Compiling TypeScript & bundling frontend with Vite...")
        npm_cmd = "npm install && npm run build" if os.name == "nt" else ["npm", "run", "build"]
        run_cmd("npm install", cwd=str(portal_dir), exit_on_error=False)
        run_cmd("npm run build", cwd=str(portal_dir), exit_on_error=False)
        if dist_dir.exists():
            print("  ✅ Admin portal built successfully -> scripts/admin-portal/dist")
        else:
            print("  ⚠️ Build skipped or failed. Falling back to development server mode.")
    elif dist_dir.exists():
        print("  ✅ Pre-built Admin Portal found in scripts/admin-portal/dist.")
    else:
        print("  ⚠️ NPM not found. Portal will run in API-only or remote UI mode.")


def setup_database_and_ingest(has_docker):
    """Initialize PGVector and ingest catalogs."""
    print("\n🐘 Step 5/6: Initializing PGVector Database & Catalog Ingestion...")
    if has_docker:
        print("  • Starting PostgreSQL 16 + PGVector container (holycow-pgvector)...")
        run_cmd("docker compose up -d pgvector", exit_on_error=False)
        print("  • Waiting 5 seconds for PostgreSQL to initialize...")
        time.sleep(5)

    print("  • Running PGVector schema creation and catalog vector indexing...")
    ingest_cmd = [sys.executable, "holycow_index.py", "ingest"]
    run_cmd(ingest_cmd, exit_on_error=False)


def create_launchers():
    """Generate quick-launch scripts."""
    print("\n🚀 Step 6/6: Creating Shortcut Launchers...")

    # Windows Launcher
    start_bat = PROJECT_ROOT / "start_holycow.bat"
    start_bat.write_text(f"""@echo off
title HOLYCOW INDEX 2.0
cd /d "{PROJECT_ROOT}"
echo ========================================================
echo   Starting HOLYCOW INDEX 2.0 (Backend, PGVector & MCP)
echo ========================================================
echo   - Web Admin Portal:   http://127.0.0.1:8777/portal/
echo   - Glassix MCP Server: http://127.0.0.1:8777/mcp
echo   - API Documentation:  http://127.0.0.1:8777/docs
echo ========================================================
"{sys.executable}" holycow_index.py serve
pause
""", encoding="utf-8")

    # Linux Launcher
    start_sh = PROJECT_ROOT / "start_holycow.sh"
    start_sh.write_text(f"""#!/usr/bin/env bash
cd "{PROJECT_ROOT}"
echo "========================================================"
echo "  Starting HOLYCOW INDEX 2.0 (Backend, PGVector & MCP)"
echo "========================================================"
echo "  - Web Admin Portal:   http://127.0.0.1:8777/portal/"
echo "  - Glassix MCP Server: http://127.0.0.1:8777/mcp"
echo "  - API Documentation:  http://127.0.0.1:8777/docs"
echo "========================================================"
"{sys.executable}" holycow_index.py serve
""", encoding="utf-8")
    try:
        os.chmod(str(start_sh), 0o755)
    except Exception:
        pass

    print(f"  ✅ Created launcher: {start_bat.name}")
    print(f"  ✅ Created launcher: {start_sh.name}")


def install():
    """Execute complete installation."""
    print_banner()
    print("🚀 Initiating HOLYCOW INDEX 2.0 Automated Installation...\n")
    prereqs = check_prerequisites()
    setup_env_file()
    install_dependencies()
    build_admin_portal(prereqs["npm"])
    setup_database_and_ingest(prereqs["docker"])
    create_launchers()

    print("\n" + "=" * 75)
    print("🎉 HOLYCOW INDEX 2.0 Installation Completed Successfully!")
    print("=" * 75)
    print("\n👉 How to start the application:")
    print("   • Windows: Double click 'start_holycow.bat' or run 'py -3.12 holycow_index.py serve'")
    print("   • Linux:   Run './start_holycow.sh'")
    print("   • Docker:  Run 'docker compose up -d'")
    print("\n🔗 Access Endpoints:")
    print("   • Admin Portal:        http://127.0.0.1:8777/portal/ (or :3000)")
    print("   • Glassix MCP Server:  http://127.0.0.1:8777/mcp")
    print("   • API Swagger Docs:    http://127.0.0.1:8777/docs\n")


def uninstall(purge_data=False):
    """Execute complete uninstallation."""
    print_banner()
    print("🗑️ Initiating HOLYCOW INDEX 2.0 Uninstallation...\n")

    # Stop Docker containers
    if shutil.which("docker"):
        print("➜ Stopping and removing Docker containers...")
        run_cmd("docker compose down", exit_on_error=False)

    # Clean build artifacts
    print("➜ Cleaning build artifacts and caches...")
    cleanup_dirs = [
        PROJECT_ROOT / "scripts" / "admin-portal" / "dist",
        PROJECT_ROOT / "scripts" / "admin-portal" / "node_modules",
        PROJECT_ROOT / ".pytest_cache",
        PROJECT_ROOT / ".coverage",
    ]
    for p in cleanup_dirs:
        if p.is_dir():
            try:
                shutil.rmtree(p)
                print(f"  • Removed directory: {p.relative_to(PROJECT_ROOT)}")
            except Exception as e:
                print(f"  ⚠️ Could not remove {p}: {e}")
        elif p.is_file():
            try:
                p.unlink()
                print(f"  • Removed file: {p.relative_to(PROJECT_ROOT)}")
            except Exception:
                pass

    # Remove launchers
    for launcher in [PROJECT_ROOT / "start_holycow.bat", PROJECT_ROOT / "start_holycow.sh"]:
        if launcher.exists():
            launcher.unlink()
            print(f"  • Removed launcher: {launcher.name}")

    if purge_data:
        print("⚠️ PURGE DATA option selected. Removing databases and catalogs...")
        data_dirs = [PROJECT_ROOT / "state", PROJECT_ROOT / "out_catalogs"]
        for d in data_dirs:
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
                print(f"  • Deleted: {d.relative_to(PROJECT_ROOT)}")
    else:
        print("ℹ️ Kept 'out_catalogs/' and 'state/' to preserve your scraped products.")

    print("\n" + "=" * 75)
    print("✅ HOLYCOW INDEX 2.0 Uninstalled Cleanly!")
    print("=" * 75 + "\n")


def main():
    parser = argparse.ArgumentParser(description="🐮 HOLYCOW INDEX 2.0 - Installer & Uninstaller")
    parser.add_argument("action", choices=["install", "uninstall", "status"], default="install", nargs="?",
                        help="Action to perform: install, uninstall, or status")
    parser.add_argument("--purge-data", action="store_true", help="Delete all catalog and database files on uninstall")
    args = parser.parse_args()

    if args.action == "install":
        install()
    elif args.action == "uninstall":
        uninstall(purge_data=args.purge_data)
    elif args.action == "status":
        print_banner()
        check_prerequisites()
        env_exists = (PROJECT_ROOT / ".env").exists()
        dist_exists = (PROJECT_ROOT / "scripts" / "admin-portal" / "dist").exists()
        print(f"  • Configuration (.env): {'✅ Configured' if env_exists else '❌ Missing'}")
        print(f"  • Admin Portal Build:   {'✅ Built' if dist_exists else '⚠️ Not Built'}")


if __name__ == "__main__":
    main()
