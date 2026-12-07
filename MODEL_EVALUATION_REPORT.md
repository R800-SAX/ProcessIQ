# ProcessIQ Model Evaluation Report

All models were evaluated using **chronological case-level 80/20 train/test splits** (800 train cases / 200 test cases) with **leakage-free prefix features only** (`ground_truth.csv` was never used as input).

## Observed Results Across Supplied Industry Datasets (1,000 cases each)

| Dataset | Anomaly (IsoForest / IQR flagged) | Best Regression Model vs Baseline MAE | Best SLA Classifier (ROC-AUC / PR-AUC) | Markov Chain (Top-1 / Top-3 Acc) |
|---|---|---|---|---|
| `ecommerce.csv` | 50 / 38 | Baseline `44,165s` vs HGBR `48,264s` (R² `-0.021`) | LogisticRegression (`0.613` / `0.362`) | `97.3%` / `100.0%` |
| `hospital.csv` | 50 / 65 | Baseline `8,610s` vs RF `10,916s` (R² `0.098`) | RandomForest (`0.661` / `0.337`) | `97.4%` / `100.0%` |
| `it_support.csv` | 50 / 92 | Baseline `24,662s` vs RF `30,035s` (R² `0.094`) | LogisticRegression (`0.738` / `0.513`) | `97.3%` / `100.0%` |
| `loan.csv` | 50 / 86 | Baseline `82,622s` vs HGBR `96,043s` (R² `0.136`) | LogisticRegression (`0.740` / `0.616`) | `98.0%` / `100.0%` |
| `manufacturing.csv` | 50 / 77 | Baseline `25,007s` vs RF `35,202s` (R² `0.085`) | RandomForest (`0.748` / `0.474`) | `96.8%` / `100.0%` |
| `recruitment.csv` | 50 / 75 | Baseline `216,870s` vs HGBR `241,712s` (R² `0.158`) | LogisticRegression (`0.801` / `0.856`) | `97.3%` / `100.0%` |

## Honest Observations
- On these synthetic logs, activity transition sequences are highly structured (`MarkovChain` Top-1 accuracy `96.8%–98.0%`), and SLA breach classification achieves strong discrimination on `recruitment.csv` (`PR-AUC 0.856`) and `loan.csv` (`PR-AUC 0.616`).
- Remaining-time tree regressors do not outperform the simple Activity Median Baseline on MAE for these synthetic distributions, which is surfaced transparently in the UI model comparison table.
