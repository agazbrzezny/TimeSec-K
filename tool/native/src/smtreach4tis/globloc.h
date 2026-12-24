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

#ifndef GLOBLOC_H
#define GLOBLOC_H

#include <vector>
#include "auxtypes.h"
#include "boolform.h"
#include "location.h"

using std::vector;

class GlobLoc
{
    friend bool operator==(const GlobLoc&, const GlobLoc&);
    friend BoolForm equal(const GlobLoc&, const GlobLoc&);
public:
    GlobLoc(int nr_of_components, int pathNr, int depth);
    ~GlobLoc() = default;
    size_t size() const;
    size_t size(int k) const;
    const Location& operator[](int k) const;
    BoolForm bef(int comp, int locNr) const;
    BoolForm allZero() const;
    void show() const;

private:
    int pathNr;
    int depth;
    vector< Location > location;
};

#endif
