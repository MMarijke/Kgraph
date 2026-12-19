---
title: Backpropagation
aliases: [backprop, backward pass]
tags: [machine-learning, optimization]
---
# Backpropagation

An algorithm that computes the gradient of a loss with respect to every weight by applying the chain rule layer by layer, from output back to input. It is the workhorse behind [[Gradient Descent]] training.

```python
loss.backward()   # autograd runs backprop
opt.step()        # gradient descent update
```

It is often criticised as biologically implausible: it needs symmetric forward and backward weights and a global error signal. Compare with local rules such as [[Hebbian Learning]] and with [[Predictive Coding]]. The same procedure is used for every layer of a neural network.
