"""Start Muarrib. The modern window needs pywebview (Edge WebView2); if it can't start, the
classic window opens instead. `python run.py --classic` opens the classic window directly."""
import sys

if __name__ == "__main__":
    if "--classic" not in sys.argv:
        try:
            from muarrib.webapp import main
            main()
            sys.exit(0)
        except ImportError as e:
            print(f"pywebview unavailable ({e}); opening the classic window", file=sys.stderr)
    from muarrib.gui import main
    main()
