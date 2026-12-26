# StatModeling link audit · 2004

I recommend reviewing seven posts before replay. Several links appear inside
added sentences, including text inside a research quotation. Removing the
hyperlink alone would leave misleading prose. No site edits were made.

## Likely promotional insertions

[Review sheet](review.csv) lists the exact anchor text, target and source post.
Compare against the last clean WordPress revision or an older capture. Preserve
the rest of the article and any legitimate subsequent corrections.

| Post | Recommended repair |
| --- | --- |
| [Partial pooling](https://statmodeling.stat.columbia.edu/2004/10/26/partial_pooling/) | Remove the credit-repair clause interrupting the discussion of six-way interactions. |
| [Living Poor, Voting Rich](https://statmodeling.stat.columbia.edu/2004/11/03/living_poor_vot/) | Check the gun-review digression against the original paragraph and roll back the promotional wording. |
| [Bayesian Software Validation](https://statmodeling.stat.columbia.edu/2004/11/04/bayesian_softwa/) | Remove the bracketed TechLoris reference. Keep the paper link beside it. |
| [Forest clearing](https://statmodeling.stat.columbia.edu/2004/11/18/estimating_spat/) | Restore the quoted text from the source paper or a clean revision. It currently endorses two US tree services. |
| [Ranking colleges](https://statmodeling.stat.columbia.edu/2004/11/30/ranking_college/) | Check the education guide, short link and optometry passage together. One destination dates from 2020. These are less certain because the subject fits. |
| [Against parsimony](https://statmodeling.stat.columbia.edu/2004/12/10/against_parsimo/) | Remove the Portuguese gambling promotion after comparing the ending with a clean revision. |
| [Multiple imputation](https://statmodeling.stat.columbia.edu/2004/12/14/multiple_imputa/) | Keep the statistical dental example. Restore the original wording around the dentist and implant promotions. |

These are editorial judgments. The public text cannot establish who made an
edit or when. Check revision authors and dates for clustering before applying
the same repair elsewhere. After editing, recheck the seven rendered posts
for the 11 anchors and compare surrounding paragraphs with clean copies.

## Broken references

[Links](links.csv) maps 71 references on 32 posts to 69 distinct targets.
[Results](results.csv) gives the observed status, redirect destination and
15 possible Wayback replacements. Treat the targets as untrusted.

* Six targets returned 404. Three have promising captures for the [Rice poetry page](https://web.archive.org/web/20041030141948/http://www.cs.rice.edu:80/~ssiyer/minstrels/poems/750.html), [Maryland crab page](https://web.archive.org/web/20041210001236/http://www.mdsg.umd.edu:80/crabs/manage.html) and [radon site](https://web.archive.org/web/20050209165545/http://www.stat.columbia.edu:80/~radon/). The other three are in the promotional review.
* Three destinations lost the reference. The Florida voting paper redirects to a general Berkeley page. Try the [same-day PDF capture](https://web.archive.org/web/20041119182918/http://ucdata.berkeley.edu/new_web/VOTE2004/election04_WP.pdf). DeLong’s post lands on a hosting page and the Rubaiyat domain leads to a domain seller.
* Six more returned 403, two returned 429 and six had connection or timeout failures. Retry before changing any of these. The remaining 46 responded successfully without an obvious redirect mismatch. Some still appear promotional.

## Scope and method

On December 25, 2026 (Pacific), I extracted external links visible in the
indexed [year archive](https://statmodeling.stat.columbia.edu/2004/) and pages
[2](https://statmodeling.stat.columbia.edu/2004/page/2/) and
[3](https://statmodeling.stat.columbia.edu/2004/page/3/). The index can normalize
schemes and escapes. Check the actual href before editing. This covers visible
external text links, excludes comments and navigation, and may miss links
inside images, collapsed text or omitted markup.

I checked unique targets with lychee 0.24.2 using three concurrent requests,
15-second timeouts, no retries and private addresses excluded. I reviewed
redirects separately. For selected references I queried the Internet Archive
availability API near publication or the date implied by a later link. The
API reported available captures. I have not verified their contents. Compare
the page title, author, date and document before proposing a substitution.
