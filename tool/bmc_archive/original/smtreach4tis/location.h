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

#ifndef LOCATION_H
#define LOCATION_H

#include "boolform.h"

class Location
{
    friend bool operator==(const Location&, const Location&);
    friend BoolForm equal(const Location&, const Location&);
    friend BoolForm equal(const Location&, int locNr);

public:
    Location(int pathNr, int depth, int compNr);
    ~Location() = default;
    BoolForm equal(int locNr) const;
    int size() const;
    void show() const;
private:
    int pathNr;
    int depth;
    int compNr;
};

#endif
