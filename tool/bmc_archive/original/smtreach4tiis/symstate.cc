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

#include <iostream>
#include "auxtypes.h"
#include "symstate.h"
#include "target.h"

using std::cerr, std::endl, std::flush;

SymState::SymState(int nrOfComp, int nrOfClocks, int pathNr, int depth)
    :   globAct(nrOfComp, pathNr, depth), globLoc(nrOfComp, pathNr, depth),
        cv(nrOfClocks, pathNr, depth), delta(pathNr, depth)
{
}

size_t SymState::size() const
{
    return globAct.size() + globLoc.size();
}
    
void SymState::show() const
{
    cerr << "(" << flush;
    globAct.show();
    globLoc.show();
    cerr << "(";
    cerr << endl << flush;
}

BoolForm SymState::isTimeTrans() const
{
    return delta.gt(0);
}

BoolForm SymState::isActionTrans() const
{
    return delta.zero();
}

