#ifndef SYMSTATE_H
#define SYMSTATE_H

#include "globact.h"
#include "globloc.h"
#include "clockval.h"
#include "delta.h"


class SymState
{
    friend class NetTimedModel;
    //friend class EctlTransl;
public:
    SymState(int nrOfComp, int nrOfClocks, int pathNr, int depth);
    SymState(const SymState&) = default;
    ~SymState() = default;
    void show() const;
    size_t size() const;
    BoolForm isTimeTrans() const;
    BoolForm isActionTrans() const;
    ClockVal const& getClockVal() const { return cv; }

private:
    GlobAct globAct;
    GlobLoc globLoc;
    ClockVal cv; // wartościowania zegarów
    Delta delta;
};

#endif
