/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4EMTL,                                      *
 *  a program of Bounded Model Checking for EMTL.                         *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#ifndef GETCOPYRIGHT_H
#define GETCOPYRIGHT_H

#include <iostream>
#include <cstring>
#include <string>
#include <vector>
#include "utils.h"
#include "getcopyright.h"

using namespace std;

char a[][64] = {
    {
        0x6d, 0x4f, 0x44, 0x4f, 0x58, 0x4b, 0x5e, 0x4f,
        0x4e, 0x0a, 0x48, 0x53, 0x0a, 0x68, 0x67, 0x69,
        0x1e, 111, 105, 0x7e, 0x66, 121, 0x0a,
        0x00
    },
    {
        0x69, 0x45, 0x5a, 0x53, 0x58, 0x43, 0x4d, 0x42, 0x5e, 0x0a,
        0x02, 0x69, 0x03, 0x0a, 0x6b, 0x44, 0x4e, 0x58, 0x50, 0x4f,
        0x40, 0x0a, 0x70, 0x48, 0x58, 0x50, 0x4f, 0x50, 0x44, 0x53,
        0x0a, 0x16, 0x4b, 0x04, 0x50, 0x48, 0x58, 0x50, 0x4f, 0x50,
        0x44, 0x53, 0x6a, 0x4d, 0x47, 0x4b, 0x43, 0x46, 0x04, 0x49,
        0x45, 0x47, 0x14, 0x0a,
        0x00
    }
};

vector< string > getCopyRight()
{
    char b[64];
    vector< string > mcr;
    strcpy(b, a[0]);
    mcr.push_back((char *) frobnicate(b, strlen(a[0])));
    strcpy(b, a[1]);
    mcr.push_back((char *) frobnicate(b, strlen(a[1])));
    bzero(b, 64);
    return mcr;
}

#endif

