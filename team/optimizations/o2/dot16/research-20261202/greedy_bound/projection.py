"""Compute conservative competing-row dot bounds without allocating a vocabulary Gram matrix."""
import numpy as np


def real_weights(weights,scales):
    return (weights*scales.astype("f8")[:,:,None]).reshape(len(weights),-1)


def row_bounds(matrix,ids,norm_squared=None):
    ids=np.asarray(ids,dtype=np.intp)
    squares=np.einsum("ij,ij->i",matrix,matrix) if norm_squared is None else norm_squared
    products=matrix[ids]@matrix.T
    products[np.arange(len(ids)),ids]=-np.inf
    largest=np.sqrt(squares.max())
    # A binary64 product of real GS32 components may round. The absolute
    # margin dominates summation error even when terms nearly cancel.
    cushion=(1.0+largest*np.sqrt(squares[ids]))*2**-38
    upper=products.max(axis=1)+cushion
    squared=squares[ids]+(1.0+squares[ids])*2**-38
    table=np.column_stack((upper,squared)).astype("<f4")
    return np.nextafter(table,np.float32(np.inf))
