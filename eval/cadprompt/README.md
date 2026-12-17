# CADPrompt subset (experiment E5)

E5 runs Caliper on prompts from a public benchmark. The benchmark is not in this repo: only the ids of the 40 prompts we use are (`subset.json`).

## Where it comes from

- **Dataset:** CADPrompt, released with "Generating CAD Code with Vision-Language Models for 3D Designs" (CADCodeVerify; Alrashedy, Tambwekar, Zaidi, Langwasser, Xu, Gombolay; ICLR 2025; arXiv 2410.05340).
- **Repository:** https://github.com/Kamel773/CAD_Code_Generation
- **Version used:** commit `33dcecd6087ff7b8a4454b1ba4d56504a6364399` (2025-02-28), folder `CADPrompt/`. GitHub's archive of that commit (`https://codeload.github.com/Kamel773/CAD_Code_Generation/tar.gz/33dcecd6087ff7b8a4454b1ba4d56504a6364399`) had sha256 `9d8421ce050acb29e2d66805aec95a2cfd03fa485ab568dcea347d7409fd5991` on 2026-10-11.
- **Paper version:** arXiv 2410.05340v2 (revised 2025-02-28), the ICLR 2025 version.
- **What it holds:** 200 folders, one per part. Each has two prompts (one without sizes, one "with specific measurements"), the expert's CadQuery script (`Python_Code.py`), and the part as STL, OBJ and JSON. Its README says the 3D objects are sourced from DeepCAD (Wu, Xiao, Zheng; ICCV 2021).

## License

The repository has no license file, and its README states no license. It describes CADPrompt as a benchmark "to benchmark progress" and asks for a citation. We use it only that way:

- We copy none of its files into this repo: no prompt text, no expert script, no mesh. `subset.json` holds ids only.
- We run each expert script unchanged in our sandbox to get the reference shape, score our own designs against it, and commit only our designs' numbers.
- We cite the paper wherever the numbers appear.

Because no license is stated, a person should confirm this use is fine before the numbers are published outside the hackathon. Checked on 2026-10-11.

## Get it

```bash
git clone https://github.com/Kamel773/CAD_Code_Generation ~/CAD_Code_Generation
git -C ~/CAD_Code_Generation checkout 33dcecd6087ff7b8a4454b1ba4d56504a6364399
```

## The subset

`python eval/e5.py subset --data ~/CAD_Code_Generation/CADPrompt` sorts the 200 folder names and takes `random.Random(0).sample(names, 40)`. `subset.json` is its output. We use each part's prompt with specific measurements (`Natural_Language_Descriptions_Prompt_with_specific_measurements.txt`): without sizes a part's proportions can't be scored against a reference.

## Run it (on the GX10)

```bash
python eval/e5.py truth --data ~/CAD_Code_Generation/CADPrompt                      # the expert scripts, in the sandbox
flock ~/qwen.lock python eval/e5.py run --data ~/CAD_Code_Generation/CADPrompt      # Qwen, both modes, every prompt
```

`truth` writes `eval/results_e5/ground_truth.jsonl` (which expert scripts built; the ones that didn't are dropped and listed there). `run` writes `eval/results_e5/runs.jsonl`, one row per prompt and mode. `eval/e5.py`'s header and docstrings say how each number is measured.
