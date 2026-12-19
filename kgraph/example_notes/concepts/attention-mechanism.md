---
title: Attention Mechanism
aliases: [self-attention]
tags: [deep-learning, machine-learning]
---
# Attention Mechanism

Lets each position in a sequence weigh every other position when building its representation, using softmax(QKᵀ/√d)·V. It is the core operation of the [[Transformer]] and is trained end-to-end by [[Gradient Descent]].

The name echoes selective attention in the brain, but the resemblance is loose.
