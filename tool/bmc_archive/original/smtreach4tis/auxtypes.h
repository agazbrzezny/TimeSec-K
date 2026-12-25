/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4EMTL,                                      *
 *  a program of Bounded Model Checking for EMTL.                         *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#ifndef AUXTYPES_H
#define AUXTYPES_H

#include <string>
#include <vector>
#include <set>
#include <functional>

using std::vector, std::set, std::pair, std::less;

typedef int Num;

typedef vector< int > LensInBits;

typedef long long int64;

typedef vector< int > IntVect;

typedef vector< Num > NumVect;

typedef vector< NumVect > NumVectVect;

typedef set< Num, less< Num > > NumSet;

typedef vector< NumSet > NumSetVector;

typedef set< NumSet > PowerSet;

typedef pair< Num, Num > Pair;

typedef pair<int, int> IntPair;

typedef pair< Pair, Num > Trio;

typedef pair< Pair, Pair > Quartet;

// typedef pair< Quartet, Num > Quintet;

#endif

