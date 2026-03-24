"""
Backup the SQLite history, then reset the database and optionally clear generated assets.
"""
import argparse
import shutil
from datetime import datetime
from pathlib import Path

from app.database import init_db


def clear_images(images_dir: Path) -> None:
    if not images_dir.exists():
        return
    for child in images_dir.iterdir():
        if child.is_file():
            child.unlink()
        else:
            shutil.rmtree(child, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Backup and reset the Project Eve chat history.")
    parser.add_argument(
        "--reset-images",
        action="store_true",
        help="Delete all generated photos from data/images after the backup.",
    )
    args = parser.parse_args()

    data_dir = Path("data")
    backup_dir = data_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "app.db"

    if not db_path.exists():
        print("No database file found; nothing to back up.")
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"app_backup_{timestamp}.db"
        shutil.copy(db_path, backup_path)
        print(f"Backed up current database to {backup_path}")
        db_path.unlink()
        print("Removed the old database file.")

    if args.reset_images:
        images_dir = data_dir / "images"
        clear_images(images_dir)
        print("Cleared generated image cache.")

    init_db()
    print("Recreated the SQLite schema with the new persona_variant + proactive columns.")


if __name__ == "__main__":
    main()
