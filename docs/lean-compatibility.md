# LEAN compatibility

Built the upstream LEAN launcher at revision
[65e09859fae6](https://github.com/QuantConnect/Lean/tree/65e09859fae6287e9e70ae7fcce3ff478ea2fdb0)
with .NET SDK 10.0.404 on Linux. Used the source distribution's local C# sample and bundled
data. The sample reproduced one filled order, a start equity of 100000, and an ending equity
of 101691.92. These are upstream smoke-test assertions. FishingForAlphas has no verified
LEAN ORB, futures, or options execution parity yet.

From the pinned checkout, with .NET 10 and a Python 3.12 shared library installed:

```sh
dotnet build Launcher/QuantConnect.Lean.Launcher.csproj -m:1 -c Release
test_results="$(mktemp -d)"
cd Launcher/bin/Release
dotnet QuantConnect.Lean.Launcher.dll \
  --environment backtesting \
  --algorithm-type-name BasicTemplateAlgorithm \
  --results-destination-folder "$test_results" \
  --close-automatically true
```

Set `PYTHONNET_PYDLL` to the path to the Python shared library if it is not discovered.
Verify the order events and the `statistics` object in `BasicTemplateAlgorithm-summary.json`.

NuGet audit flagged high severity [DotNetZip](https://github.com/advisories/GHSA-xhg6-9j5j-w4vf)
and critical severity [System.Drawing.Common](https://github.com/advisories/GHSA-rxg9-xrhp-64gj)
advisories, plus advisories for WCF and HTTP dependencies. A production candidate needs a clean
resolved dependency audit or documented mitigation, and a replay comparison that covers explicit
data availability, fill timing, fees, and holiday and early-close sessions. The spike did not add
a LEAN package, runtime, or market dataset to FishingForAlphas.
