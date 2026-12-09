import re, sys, json, unicodedata

Q = [
 ("2505.22954", "Only agents that compile successfully and retain the ability to edit a given codebase are added to the DGM archive"),
 ("2505.22954", "All others are discarded"),
 ("2505.22954", "the open-ended exploration process described in Section 3 is kept fixed"),
 ("2505.22954", "This design choice was made due to limited computational budget"),
 ("2505.22954", "we evaluate the coding agent on more tasks when we are more confident that it is a relatively strong performer"),
 ("2505.22954", "We run the DGM for 80 iterations"),
 ("2505.22954", "which does not include the open-ended exploration process"),
 ("2505.22954", "within isolated sandboxed environments"),
 ("2504.15228", "as the meta-agent, which is instructed to look through the archive, identify an improvement, and implement it"),
 ("2504.15228", "The API cost of the 15 iteration run was approximately $7,000"),
 ("2504.15228", "This path dependency may lead to higher variance agent runs"),
 ("2410.04444", "including the parts responsible for the analysis and modification processes"),
 ("2410.04444", "temporary performance drops (92%)"),
 ("2410.04444", "We report the test accuracy and the 95% bootstrap confidence interval"),
 ("2506.10943", "we sample 5 self-edit generations for each passage"),
 ("2506.10943", "subsequent iterations yield diminishing returns"),
 ("2506.10943", "each self-edit evaluation takes approximately 30"),
 ("2310.02304", "attempts at reward-hacking in later iterations"),
 ("2310.02304", "Our seed improvement program simply prompts an LM to generate candidate improvements"),
 ("2506.13131", "Evaluation cascade (hypothesis testing)"),
 ("2506.13131", "evaluated on the next stage only if they achieve sufficiently promising results in all earlier stages"),
 ("2506.13131", "inspired by a combination of the MAP elites algorithm and island-based population models"),
 ("2506.13131", "averaged over three independent runs of AlphaEvolve"),
 ("2406.11695", "a stochastic mini-batch evaluation function for learning a surrogate model"),
 ("2406.11695", "Optimizers are run for a budget of 20"),
 ("2505.03335", "The use of held-out examples discourages overfitting"),
 ("2508.05004", "determine the pseudo-label via majority vote"),
 ("2508.05004", "only if its correctness falls within an informative band"),
 ("2508.05004", "All results are reported based on the held-out test sets"),
 ("2408.06292", "Review ensembling (5 reviews) and subsequent meta-aggregation"),
 ("2408.06292", "conditional on the existing archive"),
 ("2305.16291", "we ask it to act as a critic"),
 ("2305.16291", "discovering 63 unique items within 160 prompting iterations"),
 ("2411.01775", "environments are often naturally represented as code"),
 ("2411.01775", "a simple validity check for maximum height and maximum height difference thresholds"),
 ("2411.01775", "select the best-performing policy"),
 ("2411.01775", "20 diverse parkour tasks"),
 ("2411.01775", "Experiments are run over 3 seeds"),
 ("2406.01967", "we train policies using 3 random seeds and report average as well as standard deviation"),
 ("2406.01967", "15 out of the 16 policies resulted in jerky and dangerous behavior"),
 ("2505.17016", "We conduct experiments with 3 random seeds and plot the mean and variance"),
 ("2411.02337", "We conduct four sets of experiments, each utilizing a distinct random seed"),
 ("2411.02337", "novel tasks are autonomously generated from unsuccessful attempts"),
]

def norm(s):
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " ")
    s = re.sub(r"\s+", " ", s)
    return s.lower()

cache = {}
bad = 0
for pid, needle in Q:
    if pid not in cache:
        cache[pid] = norm(open("txt/%s.txt" % pid, encoding="utf-8").read())
    ok = norm(needle) in cache[pid]
    if not ok:
        bad += 1
        print("FAIL", pid, "|", needle[:90])
print("checked", len(Q), "failures", bad)