import os
import runpy

# Public deployment is demo-only: never expose the private Gemini key.
os.environ["PUBLIC_DEMO"] = "1"
os.environ["GEMINI_API_KEY"] = ""
os.environ.pop("GOOGLE_API_KEY", None)

runpy.run_path("app.py", run_name="__main__")
