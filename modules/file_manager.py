"""
파일 관리 모듈 (File Manager)
==============================
로컬 파일 검색, 이동, 분류 기능을 제공합니다.

도구 접두사: fm_  (file manager)

제공 도구:
  fm_list_directory   - 폴더 내용 보기
  fm_search_files     - 파일 이름으로 검색
  fm_recent_files     - 최근 수정된 파일 목록
  fm_file_info        - 파일 정보 (크기, 수정일 등)
  fm_move_file        - 파일 이동 (자동 백업)
  fm_copy_file        - 파일 복사
  fm_organize_folder  - 폴더를 확장자별로 자동 정리
  fm_disk_usage       - 디스크 사용량 확인
  fm_list_backups     - 백업 목록 조회
  fm_restore_file     - 백업에서 파일 복구
  fm_operation_log    - 최근 작업 로그 조회
"""

import os
import shutil
import time
import json
import hashlib
from datetime import datetime, timedelta
from pathlib import Path

from mcp.types import Tool, TextContent


# 안전을 위해 민감한 시스템 폴더는 건드리지 않도록 블랙리스트
PROTECTED_PATHS = [
    "C:\\Windows",
    "C:\\Program Files",
    "C:\\Program Files (x86)",
    "C:\\ProgramData",
]

# 백업 및 로그 디렉토리
BACKUP_ROOT = Path.home() / ".k-personal" / "backups"
LOG_FILE = Path.home() / ".k-personal" / "operation_log.jsonl"

# 백업 보관 기간 (일)
BACKUP_RETENTION_DAYS = 30
# 최대 백업 수
MAX_BACKUPS = 100


def _ensure_dirs():
    """백업 및 로그 디렉토리 생성."""
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)


def _is_protected(path: str) -> bool:
    """시스템 보호 경로인지 확인."""
    p = os.path.abspath(path).lower()
    return any(p.startswith(protected.lower()) for protected in PROTECTED_PATHS)


def _log_operation(operation: str, src: str, dst: str = None, backup_path: str = None, success: bool = True, error: str = None):
    """작업 로그를 기록."""
    _ensure_dirs()
    entry = {
        "timestamp": datetime.now().isoformat(),
        "operation": operation,
        "src": src,
        "dst": dst,
        "backup_path": backup_path,
        "success": success,
        "error": error,
    }
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _create_backup(file_path: str) -> str | None:
    """파일을 백업하고 백업 경로를 반환. 실패 시 None."""
    _ensure_dirs()
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return None

    # 백업 파일명: 원본명_타임스탬프_해시.확장자
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    content_hash = hashlib.md5(p.read_bytes()).hexdigest()[:8]
    backup_name = f"{p.stem}_{timestamp}_{content_hash}{p.suffix}"

    # 원본 경로 구조 유지
    relative_path = p.name  # 간단히 파일명만 사용
    backup_path = BACKUP_ROOT / backup_name

    try:
        shutil.copy2(file_path, backup_path)

        # 메타데이터 저장
        meta_path = backup_path.with_suffix(backup_path.suffix + ".meta")
        meta = {
            "original_path": str(p.absolute()),
            "backup_time": timestamp,
            "original_size": p.stat().st_size,
            "original_mtime": datetime.fromtimestamp(p.stat().st_mtime).isoformat(),
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        return str(backup_path)
    except Exception as e:
        return None


def _cleanup_old_backups():
    """오래된 백업 정리."""
    if not BACKUP_ROOT.exists():
        return

    cutoff = time.time() - (BACKUP_RETENTION_DAYS * 86400)
    backups = []

    for f in BACKUP_ROOT.iterdir():
        if f.is_file() and not f.suffix == ".meta":
            backups.append((f.stat().st_mtime, f))

    # 오래된 것 먼저 정렬
    backups.sort()

    # 보관 기간 초과 또는 최대 개수 초과 삭제
    while len(backups) > MAX_BACKUPS or (backups and backups[0][0] < cutoff):
        _, old_file = backups.pop(0)
        try:
            old_file.unlink()
            meta_file = old_file.with_suffix(old_file.suffix + ".meta")
            if meta_file.exists():
                meta_file.unlink()
        except Exception:
            pass


def get_tools() -> list[Tool]:
    return [
        Tool(
            name="fm_list_directory",
            description="지정한 폴더의 파일/하위폴더 목록을 보여줍니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "폴더 경로"},
                    "show_hidden": {"type": "boolean", "default": False},
                },
                "required": ["path"],
            },
        ),
        Tool(
            name="fm_search_files",
            description="특정 폴더 아래에서 파일 이름 패턴으로 검색합니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "root": {"type": "string", "description": "검색 시작 폴더"},
                    "pattern": {"type": "string", "description": "검색 패턴 (예: *.pdf, report*.docx)"},
                    "max_results": {"type": "integer", "default": 50},
                },
                "required": ["root", "pattern"],
            },
        ),
        Tool(
            name="fm_recent_files",
            description="지정한 폴더에서 최근에 수정된 파일 목록을 가져옵니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "폴더 경로"},
                    "days": {"type": "integer", "description": "며칠 이내", "default": 7},
                    "max_results": {"type": "integer", "default": 30},
                },
                "required": ["path"],
            },
        ),
        Tool(
            name="fm_file_info",
            description="파일의 상세 정보(크기, 수정일, 생성일)를 반환합니다.",
            inputSchema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        ),
        Tool(
            name="fm_move_file",
            description="파일을 이동합니다. 덮어쓰기 전 자동 백업됩니다. 시스템 보호 경로는 거부됩니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "src": {"type": "string", "description": "원본 경로"},
                    "dst": {"type": "string", "description": "이동할 경로"},
                },
                "required": ["src", "dst"],
            },
        ),
        Tool(
            name="fm_copy_file",
            description="파일을 복사합니다. 덮어쓰기 전 대상 파일이 자동 백업됩니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "src": {"type": "string"},
                    "dst": {"type": "string"},
                },
                "required": ["src", "dst"],
            },
        ),
        Tool(
            name="fm_organize_folder",
            description=(
                "폴더 안의 파일을 확장자별 하위 폴더로 자동 정리합니다. "
                "예: Downloads 폴더를 Images/, Documents/, Videos/ 등으로 분류. "
                "dry_run=true로 먼저 미리보기를 권장합니다."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "정리할 폴더"},
                    "dry_run": {"type": "boolean", "description": "true면 실제로 이동하지 않고 계획만 보여줌", "default": True},
                },
                "required": ["path"],
            },
        ),
        Tool(
            name="fm_disk_usage",
            description="드라이브의 총 용량, 사용량, 남은 공간을 보여줍니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "드라이브 경로, 예: C:\\\\", "default": "C:\\"},
                },
            },
        ),
        Tool(
            name="fm_list_backups",
            description="저장된 백업 파일 목록을 보여줍니다. 원본 경로로 필터링 가능.",
            inputSchema={
                "type": "object",
                "properties": {
                    "filter_path": {"type": "string", "description": "특정 원본 경로로 필터링 (선택)"},
                    "max_results": {"type": "integer", "default": 20},
                },
            },
        ),
        Tool(
            name="fm_restore_file",
            description="백업에서 파일을 복구합니다. 원본 위치 또는 지정 위치로 복구 가능.",
            inputSchema={
                "type": "object",
                "properties": {
                    "backup_path": {"type": "string", "description": "복구할 백업 파일 경로"},
                    "restore_to": {"type": "string", "description": "복구 위치 (생략 시 원본 위치)"},
                },
                "required": ["backup_path"],
            },
        ),
        Tool(
            name="fm_operation_log",
            description="최근 파일 작업 로그를 조회합니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "default": 20, "description": "조회할 로그 수"},
                },
            },
        ),
    ]


async def handle_tool(name: str, args: dict) -> list:
    try:
        if name == "fm_list_directory":
            return _list_directory(args["path"], args.get("show_hidden", False))
        elif name == "fm_search_files":
            return _search_files(args["root"], args["pattern"], args.get("max_results", 50))
        elif name == "fm_recent_files":
            return _recent_files(args["path"], args.get("days", 7), args.get("max_results", 30))
        elif name == "fm_file_info":
            return _file_info(args["path"])
        elif name == "fm_move_file":
            return _move_file(args["src"], args["dst"])
        elif name == "fm_copy_file":
            return _copy_file(args["src"], args["dst"])
        elif name == "fm_organize_folder":
            return _organize_folder(args["path"], args.get("dry_run", True))
        elif name == "fm_disk_usage":
            return _disk_usage(args.get("path", "C:\\"))
        elif name == "fm_list_backups":
            return _list_backups(args.get("filter_path"), args.get("max_results", 20))
        elif name == "fm_restore_file":
            return _restore_file(args["backup_path"], args.get("restore_to"))
        elif name == "fm_operation_log":
            return _operation_log(args.get("limit", 20))
        else:
            return [TextContent(type="text", text=f"알 수 없는 도구: {name}")]
    except Exception as e:
        return [TextContent(type="text", text=f"오류 발생: {type(e).__name__}: {e}")]


def _list_directory(path: str, show_hidden: bool) -> list:
    p = Path(path)
    if not p.exists():
        return [TextContent(type="text", text=f"경로를 찾을 수 없습니다: {path}")]
    if not p.is_dir():
        return [TextContent(type="text", text=f"폴더가 아닙니다: {path}")]

    items = []
    for item in sorted(p.iterdir()):
        if not show_hidden and item.name.startswith("."):
            continue
        kind = "📁" if item.is_dir() else "📄"
        size = "" if item.is_dir() else f" ({item.stat().st_size:,} bytes)"
        items.append(f"{kind} {item.name}{size}")

    header = f"'{path}' 내용 ({len(items)}개):\n"
    return [TextContent(type="text", text=header + "\n".join(items))]


def _search_files(root: str, pattern: str, max_results: int) -> list:
    p = Path(root)
    if not p.exists():
        return [TextContent(type="text", text=f"경로를 찾을 수 없습니다: {root}")]

    matches = []
    for match in p.rglob(pattern):
        matches.append(str(match))
        if len(matches) >= max_results:
            break

    if not matches:
        return [TextContent(type="text", text=f"'{pattern}'과 일치하는 파일이 없습니다.")]

    return [TextContent(type="text", text=f"{len(matches)}개 파일 찾음:\n" + "\n".join(matches))]


def _recent_files(path: str, days: int, max_results: int) -> list:
    p = Path(path)
    if not p.exists():
        return [TextContent(type="text", text=f"경로를 찾을 수 없습니다: {path}")]

    cutoff = time.time() - (days * 86400)
    recent = []
    for f in p.rglob("*"):
        if f.is_file():
            try:
                mtime = f.stat().st_mtime
                if mtime >= cutoff:
                    recent.append((mtime, str(f)))
            except (OSError, PermissionError):
                continue

    recent.sort(reverse=True)
    recent = recent[:max_results]

    if not recent:
        return [TextContent(type="text", text=f"{days}일 이내 수정된 파일이 없습니다.")]

    lines = []
    for mtime, path_str in recent:
        dt = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
        lines.append(f"{dt}  {path_str}")
    return [TextContent(type="text", text=f"최근 {days}일간 수정된 파일 ({len(recent)}개):\n" + "\n".join(lines))]


def _file_info(path: str) -> list:
    p = Path(path)
    if not p.exists():
        return [TextContent(type="text", text=f"경로를 찾을 수 없습니다: {path}")]
    st = p.stat()
    info = [
        f"경로: {p.absolute()}",
        f"종류: {'폴더' if p.is_dir() else '파일'}",
        f"크기: {st.st_size:,} bytes",
        f"생성: {datetime.fromtimestamp(st.st_ctime).strftime('%Y-%m-%d %H:%M:%S')}",
        f"수정: {datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    return [TextContent(type="text", text="\n".join(info))]


def _move_file(src: str, dst: str) -> list:
    if _is_protected(src) or _is_protected(dst):
        _log_operation("move", src, dst, success=False, error="보호된 시스템 경로")
        return [TextContent(type="text", text="보호된 시스템 경로입니다. 이동이 거부되었습니다.")]
    if not Path(src).exists():
        _log_operation("move", src, dst, success=False, error="원본 파일 없음")
        return [TextContent(type="text", text=f"원본 파일 없음: {src}")]

    backup_path = None
    backup_msg = ""

    # 대상 파일이 존재하면 백업
    if Path(dst).exists() and Path(dst).is_file():
        backup_path = _create_backup(dst)
        if backup_path:
            backup_msg = f"\n📦 기존 파일 백업됨: {backup_path}"
        _cleanup_old_backups()

    os.makedirs(Path(dst).parent, exist_ok=True)
    shutil.move(src, dst)

    _log_operation("move", src, dst, backup_path=backup_path)
    return [TextContent(type="text", text=f"이동 완료: {src} → {dst}{backup_msg}")]


def _copy_file(src: str, dst: str) -> list:
    if _is_protected(dst):
        _log_operation("copy", src, dst, success=False, error="보호된 시스템 경로")
        return [TextContent(type="text", text="보호된 시스템 경로로 복사할 수 없습니다.")]
    if not Path(src).exists():
        _log_operation("copy", src, dst, success=False, error="원본 파일 없음")
        return [TextContent(type="text", text=f"원본 파일 없음: {src}")]

    backup_path = None
    backup_msg = ""

    # 대상 파일이 존재하면 백업
    if Path(dst).exists() and Path(dst).is_file():
        backup_path = _create_backup(dst)
        if backup_path:
            backup_msg = f"\n📦 기존 파일 백업됨: {backup_path}"
        _cleanup_old_backups()

    os.makedirs(Path(dst).parent, exist_ok=True)
    if Path(src).is_dir():
        shutil.copytree(src, dst)
    else:
        shutil.copy2(src, dst)

    _log_operation("copy", src, dst, backup_path=backup_path)
    return [TextContent(type="text", text=f"복사 완료: {src} → {dst}{backup_msg}")]


# 확장자별 분류 규칙
CATEGORY_MAP = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic"],
    "Documents": [".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".hwp"],
    "Spreadsheets": [".xls", ".xlsx", ".csv", ".ods"],
    "Presentations": [".ppt", ".pptx", ".odp", ".key"],
    "Videos": [".mp4", ".avi", ".mov", ".mkv", ".wmv", ".flv"],
    "Audio": [".mp3", ".wav", ".flac", ".m4a", ".ogg"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz"],
    "Code": [".py", ".js", ".ts", ".html", ".css", ".java", ".cpp", ".c", ".go", ".rs"],
    "Installers": [".exe", ".msi", ".dmg", ".pkg"],
}


def _organize_folder(path: str, dry_run: bool) -> list:
    p = Path(path)
    if not p.exists() or not p.is_dir():
        return [TextContent(type="text", text=f"유효한 폴더가 아닙니다: {path}")]
    if _is_protected(path):
        return [TextContent(type="text", text="보호된 시스템 폴더는 정리할 수 없습니다.")]

    plan = []  # (src, category)
    for f in p.iterdir():
        if f.is_file():
            ext = f.suffix.lower()
            category = "Other"
            for cat, exts in CATEGORY_MAP.items():
                if ext in exts:
                    category = cat
                    break
            plan.append((f, category))

    if not plan:
        return [TextContent(type="text", text="정리할 파일이 없습니다.")]

    # 카테고리별 요약
    from collections import Counter
    counter = Counter(cat for _, cat in plan)
    summary = "\n".join(f"  {cat}: {cnt}개" for cat, cnt in counter.items())

    if dry_run:
        detail = "\n".join(f"  {f.name} → {cat}/" for f, cat in plan[:20])
        more = f"\n  ... 외 {len(plan)-20}개" if len(plan) > 20 else ""
        return [TextContent(
            type="text",
            text=(
                f"[미리보기] '{path}' 정리 계획:\n{summary}\n\n"
                f"상세 (최대 20개):\n{detail}{more}\n\n"
                f"실제 이동하려면 dry_run=false로 다시 실행하세요."
            ),
        )]

    # 실제 이동
    moved = 0
    for f, cat in plan:
        target_dir = p / cat
        target_dir.mkdir(exist_ok=True)
        try:
            shutil.move(str(f), str(target_dir / f.name))
            _log_operation("organize", str(f), str(target_dir / f.name))
            moved += 1
        except Exception:
            pass

    return [TextContent(type="text", text=f"정리 완료: {moved}개 파일 이동.\n{summary}")]


def _disk_usage(path: str) -> list:
    usage = shutil.disk_usage(path)
    gb = 1024 ** 3
    pct = usage.used / usage.total * 100
    return [TextContent(
        type="text",
        text=(
            f"'{path}' 디스크 사용량:\n"
            f"  총 용량: {usage.total / gb:.1f} GB\n"
            f"  사용 중: {usage.used / gb:.1f} GB ({pct:.1f}%)\n"
            f"  남은 공간: {usage.free / gb:.1f} GB"
        ),
    )]


def _list_backups(filter_path: str = None, max_results: int = 20) -> list:
    """백업 목록 조회."""
    _ensure_dirs()

    if not BACKUP_ROOT.exists():
        return [TextContent(type="text", text="백업이 없습니다.")]

    backups = []
    for f in BACKUP_ROOT.iterdir():
        if f.is_file() and not f.name.endswith(".meta"):
            meta_path = f.with_suffix(f.suffix + ".meta")
            original_path = "알 수 없음"
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    original_path = meta.get("original_path", "알 수 없음")
                except Exception:
                    pass

            # 필터링
            if filter_path and filter_path.lower() not in original_path.lower():
                continue

            backups.append({
                "backup_path": str(f),
                "original_path": original_path,
                "backup_time": datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "size": f.stat().st_size,
            })

    # 최신순 정렬
    backups.sort(key=lambda x: x["backup_time"], reverse=True)
    backups = backups[:max_results]

    if not backups:
        return [TextContent(type="text", text="조건에 맞는 백업이 없습니다.")]

    lines = [f"📦 백업 목록 ({len(backups)}개):"]
    for b in backups:
        size_kb = b["size"] / 1024
        lines.append(f"\n  {b['backup_time']}")
        lines.append(f"    원본: {b['original_path']}")
        lines.append(f"    백업: {b['backup_path']} ({size_kb:.1f} KB)")

    return [TextContent(type="text", text="\n".join(lines))]


def _restore_file(backup_path: str, restore_to: str = None) -> list:
    """백업에서 파일 복구."""
    bp = Path(backup_path)
    if not bp.exists():
        return [TextContent(type="text", text=f"백업 파일을 찾을 수 없습니다: {backup_path}")]

    # 메타 정보에서 원본 경로 가져오기
    meta_path = bp.with_suffix(bp.suffix + ".meta")
    original_path = None
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            original_path = meta.get("original_path")
        except Exception:
            pass

    # 복구 위치 결정
    if restore_to:
        target = Path(restore_to)
    elif original_path:
        target = Path(original_path)
    else:
        return [TextContent(type="text", text="복구 위치를 지정해주세요. 원본 경로 정보가 없습니다.")]

    if _is_protected(str(target)):
        return [TextContent(type="text", text="보호된 시스템 경로로 복구할 수 없습니다.")]

    # 복구 전 기존 파일 백업
    backup_msg = ""
    if target.exists() and target.is_file():
        existing_backup = _create_backup(str(target))
        if existing_backup:
            backup_msg = f"\n📦 기존 파일 백업됨: {existing_backup}"

    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_path, target)

    _log_operation("restore", backup_path, str(target))
    return [TextContent(type="text", text=f"✅ 복구 완료: {backup_path} → {target}{backup_msg}")]


def _operation_log(limit: int = 20) -> list:
    """작업 로그 조회."""
    if not LOG_FILE.exists():
        return [TextContent(type="text", text="작업 로그가 없습니다.")]

    lines = []
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            all_lines = f.readlines()

        # 최근 것부터 가져오기
        recent_lines = all_lines[-limit:] if len(all_lines) > limit else all_lines
        recent_lines.reverse()

        for line in recent_lines:
            try:
                entry = json.loads(line.strip())
                ts = entry.get("timestamp", "")[:19]  # ISO 형식에서 초까지만
                op = entry.get("operation", "?")
                src = entry.get("src", "")
                dst = entry.get("dst", "")
                success = "✅" if entry.get("success", True) else "❌"

                if dst:
                    lines.append(f"{success} [{ts}] {op}: {src} → {dst}")
                else:
                    lines.append(f"{success} [{ts}] {op}: {src}")

                if entry.get("backup_path"):
                    lines.append(f"    📦 백업: {entry['backup_path']}")
                if entry.get("error"):
                    lines.append(f"    ⚠️ 오류: {entry['error']}")
            except Exception:
                continue
    except Exception as e:
        return [TextContent(type="text", text=f"로그 읽기 오류: {e}")]

    if not lines:
        return [TextContent(type="text", text="작업 로그가 없습니다.")]

    return [TextContent(type="text", text=f"📋 최근 작업 로그 ({min(limit, len(lines))}개):\n" + "\n".join(lines))]
