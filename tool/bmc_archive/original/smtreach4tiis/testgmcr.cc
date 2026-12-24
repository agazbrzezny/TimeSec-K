/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4EMTL,                                     *
 *  a program of Bounded Model Checking for EMTL.                        *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <iostream>
#include <string>
#include <vector>
#include "getcopyright.h"

using namespace std;

int main(int argc, char* argv[])
{
    vector< string > mcr = getCopyRight();
    cout << mcr[0] << endl;
    cout << mcr[1] << endl;
}

