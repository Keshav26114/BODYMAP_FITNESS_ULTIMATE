# References

Sources behind the dataset generator, the formulas and the labels.

| Used for | Source |
| --- | --- |
| Adult height distributions (men 175.3 cm SD 7.4, women 161.5 cm SD 6.8) | Fryar CD et al. *Anthropometric Reference Data for Children and Adults: United States, 2015–2018.* Vital Health Stat 3(46), NCHS 2021. https://stacks.cdc.gov/view/cdc/100478 |
| Typical US adult weight and waist (sanity checks on generated bodies) | CDC FastStats, Body Measurements (NHANES 2021–2023). https://www.cdc.gov/nchs/fastats/body-measurements.htm |
| Body fat from neck, waist, hip and height | Hodgdon JA, Beckett MB. *Prediction of percent body fat for U.S. Navy men and women from body circumferences and height.* NHRC Report 84-11/84-29, 1984. https://apps.dtic.mil/sti/citations/ADA143890 |
| Maintenance calories | Mifflin MD, St Jeor ST et al. *A new predictive equation for resting energy expenditure in healthy individuals.* Am J Clin Nutr 1990;51:241–247. |
| BMI bands (18.5 / 25 / 30) | World Health Organization adult BMI classification. |
| Body-fat categories (essential, athletic, fitness, average, obese) | American Council on Exercise body-fat chart. |
| Weekly set volume and hypertrophy (10+ sets per muscle per week) | Schoenfeld BJ, Ogborn D, Krieger JW. *Dose-response relationship between weekly resistance training volume and increases in muscle mass.* J Sports Sci 2017;35(11):1073–1082. https://pubmed.ncbi.nlm.nih.gov/27433992/ |
| Energy density of body-weight change (~7700 kcal/kg, partitioned fat/lean) | Hall KD. *What is the required energy deficit per unit weight loss?* Int J Obes 2008;32:573–576. |

The generator simulates people week by week. Heights come from the NHANES
distributions, body fat follows the energy balance, and waist and hip are
back-solved from the Navy equation, so every simulated body is internally
consistent. Intake is under-reported, adherence is imperfect, about 15% of
people switch goals and tests go missing. Labels come from the same rulebook
(`bodymap/rules.py`) that the web app uses.
