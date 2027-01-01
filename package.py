from pathlib import Path
import json,zipfile
from xml.etree import ElementTree
root=Path(__file__).resolve().parent
out=root.parent/"outputs"
manifest="<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<PackageManifest Version=\"2.0.0\" xmlns=\"http://schemas.microsoft.com/developer/vsx-schema/2011\">\n  <Metadata>\n    <Identity Language=\"en-US\" Id=\"codetwin-local\" Version=\"0.4.0\" Publisher=\"team12\"/>\n    <DisplayName>CodeTwin Local</DisplayName>\n    <Description xml:space=\"preserve\">Record Python edits and preview test-verified recovery with optional Apply and Undo.</Description>\n    <Categories>Other</Categories>\n    <Properties>\n      <Property Id=\"Microsoft.VisualStudio.Code.Engine\" Value=\"^1.85.0\"/>\n      <Property Id=\"Microsoft.VisualStudio.Code.ExtensionKind\" Value=\"workspace\"/>\n      <Property Id=\"Microsoft.VisualStudio.Code.ExecutesCode\" Value=\"true\"/>\n    </Properties>\n  </Metadata>\n  <Installation><InstallationTarget Id=\"Microsoft.VisualStudio.Code\"/></Installation>\n  <Dependencies/>\n  <Assets>\n    <Asset Type=\"Microsoft.VisualStudio.Code.Manifest\" Path=\"extension/package.json\" Addressable=\"true\"/>\n  </Assets>\n</PackageManifest>"
types="<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">\n  <Default Extension=\"json\" ContentType=\"application/json\"/>\n  <Default Extension=\"js\" ContentType=\"application/javascript\"/>\n  <Default Extension=\"md\" ContentType=\"text/markdown\"/>\n  <Default Extension=\"py\" ContentType=\"text/plain\"/>\n  <Default Extension=\"vsixmanifest\" ContentType=\"text/xml\"/>\n</Types>"
out.mkdir(parents=True, exist_ok=True)
ElementTree.fromstring(manifest)
ElementTree.fromstring(types)
ship="package.json extension.js exercise-history.js adaptive-hints.js mistake-memory.js history.js engine.js core.js fixture.json example.js runner.py worker.js replay.py bridge.py exercise.py exercise_cases.py deviation.py flow_index.py logic_path.py path_model.py search_paths.py search_progress.py search_direction.py search_witness.py approach.py pattern_review.py window_progress.py pointer_progress.py stack_progress.py pair_loops.py pair_lookup.py recursion_progress.py dp_rows.py dp_rolling.py dp_series.py graph_progress.py dfs_progress.py backtrack_progress.py deque_progress.py greedy_progress.py heap_progress.py prefix_progress.py list_progress.py list_reversal.py tree_progress.py apply.js incidents.js scope_review.py".split()
vsix=out/"CodeTwin-0.4.0.vsix"
with zipfile.ZipFile(vsix,"w",zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml",types)
    z.writestr("extension.vsixmanifest",manifest)
    for name in ship:
        z.write(root/name,"extension/"+name)
with zipfile.ZipFile(vsix) as z:
    assert z.testzip() is None
    assert json.loads(z.read("extension/package.json"))["version"]=="0.4.0"
with zipfile.ZipFile(out/"CodeTwin-0.4.0.zip","w",zipfile.ZIP_DEFLATED) as z:
    for name in ship+"apply-test.js incidents-test.js scope_test.py window_progress_test.py pointer_progress_test.py stack_progress_test.py pair_loops_test.py pair_lookup_test.py recursion_progress_test.py dp_rows_test.py dp_rolling_test.py dp_series_test.py graph_review_test.py flow_index_test.py logic_path_test.py path_model_test.py search_paths_test.py search_variants_test.py pattern_benchmark.py pattern_benchmark_test.py benchmark_numeric.py benchmark_structures.py benchmark_loops.py benchmark_new.py holdout_advanced.py holdout_loops.py holdout_structures.py backtrack_progress_test.py deque_progress_test.py greedy_progress_test.py heap_progress_test.py prefix_progress_test.py structure_review_test.py list_reversal_test.py tree_progress_test.py release-test.js history.ts extension.ts engine.ts compile.js smoke.js checks.js host-test.js editor-test.js approach_test.py search_direction_test.py search_witness_test.py adaptive-hints-test.js mistake-memory-test.js early-coaching-test.js exercise-history-test.js exercise-test.js exercises/student.py package.py .vscode/launch.json".split():
        z.write(root/name,"CodeTwin/"+name)
    for path in (root/"demo").glob("*.py"):
        z.write(path,"CodeTwin/demo/"+path.name)
    z.write(vsix,vsix.name)
print("Verified VSIX and created source bundle")

