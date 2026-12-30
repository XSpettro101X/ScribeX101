import sys

if "--mcp" in sys.argv[1:]:  # started by Claude or ChatGPT: no window, speaks on stdin and stdout
    from scribex101.mcp import main
else:
    from scribex101.app import main

sys.exit(main())
