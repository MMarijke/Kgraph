---
title: Hebbian Learning
aliases: [Hebb's rule, Hebbian plasticity]
tags: [learning-theory, neuroscience]
---
# Hebbian Learning

The slogan "fire together, wire together" summarises Hebb's 1949 proposal: when one neuron repeatedly helps to fire another, the connection between them strengthens.

Formally, the weight change is proportional to pre- and post-synaptic activity. Unconstrained this diverges, so variants such as Oja's rule add normalisation.

```python
# plain Hebbian update
w += eta * np.outer(post, pre)
```

[[Long-Term Potentiation]] is the best-studied biological correlate. Unlike [[Backpropagation]], Hebbian updates are *local*: they only use information available at the [[Synapse]]. Spike-timing-dependent plasticity refines the idea for a [[Spiking Neural Network]].
