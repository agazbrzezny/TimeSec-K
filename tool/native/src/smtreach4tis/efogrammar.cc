#include <boost/spirit/include/classic_core.hpp>
#include <iostream>
#include <string>
#include <vector>
#include <stdexcept>
#include "efogrammar.h"
#include "efoform.h"
#include "target.h"

using namespace std;
using namespace boost::spirit::classic;

namespace
{

string onp;
vector<string> kAgentStack;

void doEndPoint(char const* str, char const* end)
{
    string s(str, end);
    s = "e" + s;
    onp += s;
}

void doInfinity(char const* str, char const* end)
{
    string s(str, end);
    s = "^";
    onp += s;
}

void doInterval(char const*, char const*)
{
    onp += "_";
}

void doFalse(char const*, char const*)
{
    onp += "f";
}

void doTrue(char const*, char const*)
{
    onp += "t";
}

void doVAR(char const* str, char const* end)
{
    string s(str, end);
    onp += s;
}

void doNEG(char const*, char const*)
{
    onp += "~";
}

void doAND(char const*, char const*)
{
    onp += "&";
}

void doOR(char const*, char const*)
{
    onp += "+";
}

void doKAgent(char const* str, char const* end)
{
    kAgentStack.emplace_back(str, end);
}

void doPossibility(char const*, char const*)
{
    if (kAgentStack.empty()) throw std::runtime_error("Missing epistemic observer");
    onp += "P" + kAgentStack.back() + ";";
    kAgentStack.pop_back();
}

void doKnowledge(char const*, char const*)
{
    if (kAgentStack.empty()) {
        throw std::runtime_error("Missing knowledge agent");
    }
    onp += "K" + kAgentStack.back() + ";";
    kAgentStack.pop_back();
}

void doCommonOne(char const*, char const*) { onp += "C1;"; }
void doCommonTwo(char const*, char const*) { onp += "C2;"; }

void doEF(char const*, char const*)
{
    onp += "EF";
}
}

struct EfoGrammar : public grammar<EfoGrammar> {
    template <typename ScannerT>
    struct definition {

        rule<ScannerT> variable, literal, term, formula, group, factor, propform, knowledge, possibility, common;
        rule<ScannerT> endpoint, infinity, interval;

        definition(EfoGrammar const&)
        {

            variable = (ch_p('p') >> lexeme_d[(+digit_p)])[&doVAR];
            literal = variable
                      | (strlit<>("false"))[&doFalse]
                      | (strlit<>("true"))[&doTrue];

            endpoint = lexeme_d[+(digit_p)][&doEndPoint];
            infinity = (strlit<>("inf"))[&doInfinity];
            interval = (ch_p('[') >> endpoint >> strlit<>(",") >> (endpoint | infinity) >> ch_p(')'))[&doInterval];

            propform = term >> *('+' >> term)[&doOR];

            group = '(' >> propform >> ')';

            possibility = (strlit<>("Kbar") >> ch_p('[')
                        >> lexeme_d[(+digit_p | range_p('A','Z'))][&doKAgent] >> ch_p(']')
                        >> ch_p('(') >> propform >> ch_p(')'))[&doPossibility];

            knowledge = (ch_p('K') >> ch_p('[')
                        >> lexeme_d[(+digit_p | range_p('A','Z'))][&doKAgent] >> ch_p(']')
                        >> ch_p('(') >> propform >> ch_p(')'))[&doKnowledge];

            // C1/C2 mean one/two rounds of the transitive-closure unfolding.
            // Deliberately do not parse bare C[A,B] as exact common knowledge.
            common = ((strlit<>("C1") >> strlit<>("[A,B]")
                       >> ch_p('(') >> propform >> ch_p(')'))[&doCommonOne])
                   | ((strlit<>("C2") >> strlit<>("[A,B]")
                       >> ch_p('(') >> propform >> ch_p(')'))[&doCommonTwo]);

            factor = literal | group | possibility | knowledge | common | (ch_p('~') >> factor)[&doNEG];

            formula = (strlit<>("EF") >> factor)[&doEF]
                    | (strlit<>("EF_") >> interval >> factor)[&doEF];

            term = factor >> *('&' >> factor)[&doAND];

        }

        rule<ScannerT> const& start() const
        {
            return formula;
        }

    };
};


string efo2onp(string const& str)
{
    onp.clear();
    kAgentStack.clear();
    EfoGrammar efo;
    parse_info<> info = parse(str.c_str(), efo, space_p);
    if (info.full) {
        return onp;
    } else {
        return "";
    }
}

string propform2onp(string const& str)
{
    string s = efo2onp(str);
    // cerr << "RPN: " << s << endl;
    size_t pos = s.find("_");
    if (pos != s.npos) {
        s = s.substr(pos + 1);
    }
    // s = s.substr(0, s.length() - 2);
    // cerr << "RPN: " << s << endl;
    return s;
}

void testefo()
{

    EfoGrammar efonly;

    string str;

    while (getline(cin, str)) {

        onp.clear();

        if (str.empty() || str[0] == 'q' || str[0] == 'Q') {
            break;
        }

        parse_info<> info = parse(str.c_str(), efonly, space_p);

        cout << endl;

        cout << onp << endl;

        if (info.full) {
            cout << "Success\n";
            EfoForm f(onp);
            // f.convert(3);
            // cout << "PostOrder: " << f.postOrder(3) << endl << endl;
        } else {
            cout << "Failure\n";
        }

    }

}


