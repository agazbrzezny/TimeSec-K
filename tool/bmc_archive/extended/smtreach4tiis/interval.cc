/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4HLTL,                                      *
 *  a program of Bounded Model Checking for HLTL.                         *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <iostream>
#include "interval.h"

using namespace std;

Interval::Interval(int left, int right) : left(left), right(right)
{
}

void Interval::show() const
{
    cerr << "[" << left << ","  << right << ")" << endl;
}

