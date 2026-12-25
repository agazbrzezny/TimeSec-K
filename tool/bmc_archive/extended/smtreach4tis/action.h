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

#ifndef ACTION_H
#define ACTION_H

#include <vector>
#include "boolform.h"

class Action
{
public:
    Action(int pathNr, int depth, int compNr);
    ~Action() = default;
    BoolForm emptyAction() const;
    BoolForm equal(int) const;
    BoolForm neq(int) const;
    BoolForm nonEmptyAction() const;
    BoolForm zero() const;
    BoolForm nonzero() const;
private:
    int pathNr;
    int depth;
    int compNr;
};

#endif
