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

#ifndef CLOCK_H
#define CLOCK_H

#include <vector>
#include "boolform.h"
#include "delta.h"
#include "arithexp.h"

class Clock
{
    friend BoolForm equal(const Clock&, const Clock&);
    friend BoolForm equal(const Clock& clock1, const Delta& delta, const Clock& clock2);
    friend BoolForm equal(const Clock&, int);
    friend BoolForm gt(const Clock&, int);
    friend BoolForm ge(const Clock&, int);
    friend BoolForm lt(const Clock&, int);
    friend BoolForm le(const Clock&, int);
    friend BoolForm equal(const Clock&, const Clock&, int);
    friend BoolForm gt(const Clock&, const Clock&, int);
    friend BoolForm ge(const Clock&, const Clock&, int);
    friend BoolForm lt(const Clock&, const Clock&, int);
    friend BoolForm le(const Clock&, const Clock&, int);
    friend BoolForm zero(const Clock&);
public:
    Clock(int pathNr, int depth, int clockNr);
    ~Clock() = default;
    BoolForm zero() const;
    int size() const;
    void show() const;
    ArithExp floor() const;
    ArithExp frac() const;
private:
    int pathNr;
    int depth;
    int clockNr;
};

#endif

