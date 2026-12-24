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

#ifndef BOOLFORM_H
#define BOOLFORM_H

#include <vector>
#include <string>

using std::string, std::vector;

class BoolForm;
BoolForm And(const vector<BoolForm>&, bool nested = false);
BoolForm Or(const vector<BoolForm>&, bool nested = false);

class BoolForm
{
    friend BoolForm operator not(const BoolForm&);
    friend BoolForm operator and (const BoolForm&, const BoolForm&);
    friend BoolForm And(const vector<BoolForm>&, bool nested);
    friend BoolForm operator or (const BoolForm&, const BoolForm&);
    friend BoolForm Or(const vector<BoolForm>&, bool nested);
    friend BoolForm Equ(const BoolForm&, const BoolForm&);
    friend BoolForm Imp(const BoolForm&, const BoolForm&);
    friend BoolForm operator xor(const BoolForm&, const BoolForm&);
    friend bool operator==(const BoolForm&, const BoolForm&);
public:
    explicit BoolForm(bool = false);
    explicit BoolForm(string const&);
    explicit BoolForm(string&&);
    BoolForm(const BoolForm&) = default;
    BoolForm(BoolForm&&) = default;
    BoolForm& operator=(const BoolForm&) = default;
    BoolForm& operator=(BoolForm&&) = default;
    ~BoolForm() = default;
    string const& getBf() const;
    void show() const;
    bool isTrue() const;
    bool isFalse() const;
private:
    string bf;
};

#endif

