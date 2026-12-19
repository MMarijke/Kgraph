---
title: Spike Sorting
tags: [methods, electrophysiology]
---
# Spike Sorting

Grouping detected spikes into putative single neurons according to waveform shape. The usual steps are band-pass filtering, threshold detection, feature extraction (often PCA) and clustering.

The output is a table of spike times per unit that feeds the rest of the [[Data Pipeline]]. It is essential for any analysis of [[Action Potential]] timing.
