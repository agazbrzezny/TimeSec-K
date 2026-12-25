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

#ifndef ARITHEXP_H
#define ARITHEXP_H

#include <string>
#include "boolform.h"

using std::string;

class ArithExp {
    friend BoolForm equal(const ArithExp&, const ArithExp&);
    friend BoolForm lessThan(const ArithExp& x, const ArithExp& y);
    friend BoolForm le(const ArithExp& x, const ArithExp& y);
    friend BoolForm gt(const ArithExp& x, const ArithExp& y);
    friend BoolForm ge(const ArithExp& x, const ArithExp& y);
    friend BoolForm equal(const ArithExp& x, unsigned y);
    friend BoolForm isZero(const ArithExp& x);
    friend BoolForm lt(const ArithExp& x, unsigned y);
    friend BoolForm le(const ArithExp& x, unsigned y);
    friend BoolForm gt(const ArithExp& x, unsigned y);
    friend BoolForm ge(const ArithExp& x, unsigned y);
    friend bool operator==(const ArithExp&, const ArithExp&);
    friend ArithExp operator+(const ArithExp& x, const ArithExp& y);
    friend ArithExp operator+(const ArithExp& x, unsigned y);
    friend ArithExp operator-(const ArithExp& x, const ArithExp& y);
public:
    explicit ArithExp(const string&);
    explicit ArithExp(int);
    ArithExp(const ArithExp&) = default;
    ArithExp(ArithExp&&) = default;
    ArithExp& operator=(const ArithExp&) = default;
    ArithExp& operator=(ArithExp&&) = default;
    ~ArithExp() = default;
    string const& getAe() const;
private:
    string ae;
};

#endif

