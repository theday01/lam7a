"""
Standalone entrypoint for PyInstaller packaging.
Delegates all argument handling to the lamha_engine.cli module,
or runs bundled yt-dlp when invoked with --yt-dlp.
"""
import sys

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--yt-dlp':
        import yt_dlp
        raise SystemExit(yt_dlp.main(sys.argv[2:]))
    from lamha_engine.cli import main
    raise SystemExit(main())
