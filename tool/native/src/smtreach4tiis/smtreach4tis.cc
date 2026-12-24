/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4EMTLK,                                     *
 *  a program of Bounded Model Checking for EMTLK.                        *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <iostream>
#include <iomanip>
#include <cstdlib>
#include <filesystem>
#include <getopt.h>
#include "options.h"
#include "ntamodel.h"
#include "efotran.h"
#include "target.h"

using namespace std;

void printUsage(ostream& stream, string const& progName, int exitCode)
{
    stream << "Usage: " << progName << " [options] "
           << "NetworkFile FormulaFile LengthOfPath [NumberOfPaths]\n";
    stream << "-h --help               Display this usage information.\n";
    stream << "-v --version            Print version.\n";
    stream << "-t --type               Print type of module.\n";
    stream << "-f --free-path          Generate free path.\n";
    stream << "-m --model              Emit (get-model) in SMT output (default: off).\n";
    stream << "-w --weakly-monotonic   Use weakly monotonic semantics.\n";
    stream << "-K --k-timed-observation  Compare elapsed time in named K observations.\n";
    stream << "-O --k-agent-map FILE  Named agent to component map: A: 3 4 5.\n";
    stream << "-Q --k-age-quantum N[/D]  Quantize declared local event ages with positive rational resolution; default exact.\n";
    stream << "-H --k-agent-history  Synchronous equal-depth local prefix history (NOT asynchronous perfect recall).\n";
    stream << "-R --k-agent-local-recall  Bounded stutter-reduced local observation history (varying prefix lengths).\n";
    stream << "-s --supported-input    Print supported inputs.\n";
    exit(exitCode);
}

int main(int argc, char* argv[])
{
    int nextOpt;
    const char* const shortOpts = "hvtfslamwKHRO:Q:?";
    const struct option
        longOpts[] = {
        {"help",             0, NULL, 'h'},
        {"version",          0, NULL, 'v'},
        {"type",             0, NULL, 't'},
        {"free-path",        0, NULL, 'f'},
        {"supported-input",  0, NULL, 's'},
        {"only-last",        0, NULL, 'l'},
        {"action-first",     0, NULL, 'a'},
        {"model",            0, NULL, 'm'},
        {"weakly-monotonic", 0, NULL, 'w'},
        {"k-timed-observation", 0, NULL, 'K'},
        {"k-agent-map", 1, NULL, 'O'},
        {"k-age-quantum", 1, NULL, 'Q'},
        {"k-agent-history", 0, NULL, 'H'},
        {"k-agent-local-recall", 0, NULL, 'R'},
        {NULL,               0, NULL,   0}
    };
    static const char* version = "2019-09-03";
    bool initialPath = true;
    bool onlyLast = false;
    bool actionFirst = false;
    bool generateModel = false;
    bool weakly_monotonic = false;
    bool timedKnowledge = false;
    bool alignedHistory = false;
    bool localRecall = false;
    string agentMapFile;
    string ageQuantum;
    bool done = false;
    string progName = std::filesystem::path(argv[0]).filename().string();
    do {
        nextOpt = getopt_long(argc, argv, shortOpts, longOpts, NULL);
        switch (nextOpt) {
            case 'h':
                printUsage(cout, progName, 0);
                done = true;
                break;
            case 't':
                cout << "Type of module: VERIFICATOR\n";
                done = true;
                break;
            case 'v':
                cout << "Version of " << version << endl;
                done = true;
                break;
            case 'f':
                initialPath = false;
                break;
            case 's':
                cout << "Supported input: ";
                cout << "Network of diagonal timed automata ";
                cout << "and EF(Boolean with K[component/A] or Kbar[component/A]; named agents require --k-agent-map)" << endl;
                done = true;
                break;
            case 'l':
                onlyLast = true;
                break;
            case 'a':
                actionFirst = true;
                break;
            case 'm':
                generateModel = true;
                break;
            case 'w':
                weakly_monotonic = true;
                break;
            case 'K':
                timedKnowledge = true;
                break;
            case 'O':
                agentMapFile = optarg;
                break;
            case 'Q':
                ageQuantum = optarg;
                break;
            case 'H':
                alignedHistory = true;
                break;
            case 'R':
                localRecall = true;
                break;
            case -1:
                break;
            default:
                abort();
        } // switch
    } while (nextOpt != -1);
    if (done) {
        exit(0);
    }
    Options::init(initialPath, actionFirst, onlyLast, weakly_monotonic);
#ifdef DEBUG
    cerr << "Number of arguments: " << argc - optind << endl;
    for (int i = optind; i < argc; ++i) {
        cout << "Argument nr " << i - optind + 1 << " : " << argv[i] << endl;
    }
#endif
    if (argc - optind < 3) {
        cerr << "Missing arguments. Try: " << progName << " --help\n";
        exit(1);
    }
    int k = atoi(argv[optind + 2]);  // dlugosc sciezki
    if (k < 0) {
        cerr << "Length of path should be >= 0\n";
        exit(2);
    }
    if (argc - optind > 3) {
        cerr << "Too many arguments. Try: " << progName << " --help\n";
        exit(1);
    }
    // cerr << " k = " << k << endl;
    string networkFileName = string(argv[optind]);
    string formulaFileName = string(argv[optind + 1]);
    try {
    NetTimedModel model(k);
    model.readIntervals(formulaFileName);
    model.readNetwork(networkFileName);
    // model.compNrOfBits(k);
    cout << "Nodes: " << model.vertSize() << endl;
    cout << "Edges: " << model.edgesSize() << endl;
    model.readFormula(formulaFileName);
    cout << "Formula is read\n";
    EfoTransl et(model, k, generateModel, timedKnowledge, agentMapFile, ageQuantum, alignedHistory, localRecall);
    string baseFileName =
        string(networkFileName) + "-k" + string(argv[optind + 2]);
    et.checkEfoFormula(baseFileName);
    cout << endl;
    return 0;
    } catch (const std::exception& exc) {
        cerr << "FORMULA OR TRANSLATION ERROR: " << exc.what() << endl;
        return 3;
    }
}

