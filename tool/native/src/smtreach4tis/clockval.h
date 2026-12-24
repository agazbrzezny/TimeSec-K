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

#ifndef CLOCKVAL_H
#define CLOCKVAL_H

#include <vector>
#include "auxtypes.h"
#include "boolform.h"
#include "clock.h"
#include "delta.h"

using std::vector;

class ClockVal
{
    friend bool operator==(const ClockVal&, const ClockVal&);
    friend BoolForm equivalent(const ClockVal& u1, const ClockVal& u2, int cmax);
    friend BoolForm equal(const ClockVal&, const ClockVal&);
    friend BoolForm unchange(const ClockVal& v1, const ClockVal& v2, const NumSet& uc);
    friend BoolForm reset(const ClockVal& v1, const ClockVal& v2, const NumSet& rs);
    friend BoolForm timeTick(const ClockVal& u, const ClockVal& v, const Delta& delta);
    friend BoolForm timePassage(const ClockVal& u, const ClockVal& v, const Delta& delta);

public:
    ClockVal(int nr_of_clocks, int pathNr, int depth);
    ~ClockVal() = default;
    size_t size() const;
    // size_t size(int k) const;
    Clock& operator[](int clockNr);
    const Clock& operator[](int clockNr) const;
    const Clock& getClock(unsigned clockNr) const;
    BoolForm allZero() const;

private:
    int pathNr;
    int depth;
    vector<Clock> clocks;
};

#endif

