/**************************************************************************
 *                                                                        *
 *  This file is a part of SMT4ECTLS,                                     *
 *  a program for Bounded Model Checking of ECTLS.                        *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <iostream>
#include <cassert>
#include "globloc.h"
#include "target.h"

using namespace std;

GlobLoc::GlobLoc(int nr_of_components, int pathNr, int depth) : pathNr(pathNr), depth(depth)
{
    for (int compNr = 0; compNr < nr_of_components; ++compNr) {
        location.push_back(Location(pathNr, depth, compNr));
    }
}

size_t GlobLoc::size() const
{
    return location.size();
}

const Location& GlobLoc::operator[](int k) const
{
    return location[static_cast<size_t>(k)];
}


BoolForm GlobLoc::bef(int compNr, int locationNr) const
{
    BoolForm f = location[static_cast<size_t>(compNr)].equal(locationNr);
    return f;
}

void GlobLoc::show() const
{
    cerr << "(" << pathNr << ", " << depth << ")";
}

BoolForm equal(const GlobLoc& g1, const GlobLoc& g2)
{
    assert(g1.size() == g2.size());
    size_t n = g1.size();
    vector<BoolForm> vec;
    for (size_t j = 0; j < n; ++j) {
        vec.push_back(equal(g1.location[j], g2.location[j]));
    }
    return And(vec);
}

