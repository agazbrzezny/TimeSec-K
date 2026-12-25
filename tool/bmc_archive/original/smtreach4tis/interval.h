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

#ifndef INTERVAL_H
#define INTERVAL_H

class Interval
{
public:
    explicit Interval(int left, int right);
    int getLeft() const
    {
        return left;
    }
    int getRight() const
    {
        return right;
    }
    void show() const;
private:
    int left;
    int right;
};

#endif

