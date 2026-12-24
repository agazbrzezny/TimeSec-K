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

#ifndef DELTA_H
#define DELTA_H

#include "boolform.h"

class Delta
{
public:
    Delta(int pathNr, int depth);
    ~Delta() = default;
    BoolForm lt(int) const;
    BoolForm gt(int) const;
    BoolForm ge(int) const;
    BoolForm zero() const;
    int getPathNr() const;
    int getDepth() const;
private:
    int pathNr;
    int depth;
};

#endif

