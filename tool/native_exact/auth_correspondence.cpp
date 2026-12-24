// Bounded event correspondences over native BMC action variables.
// The audited model adapter declares the Running/Commit label/tuple map.
// A violation is latched by a disjunction over ALL positions of a root path.
#include <cctype>
#include <iostream>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
using namespace std;
struct Event {
  char type;
  int component, label;
  string data;
};
string combine(const string &op, const vector<string> &xs, const string &empty) {
  if (xs.empty())
    return empty;
  if (xs.size() == 1)
    return xs[0];
  string s = "(" + op;
  for (const auto &x : xs)
    s += " " + x;
  return s + ")";
}
string at(const Event &e, int depth) {
  return "(= a_0_" + to_string(depth) + "_" + to_string(e.component) + " " + to_string(e.label) +
         ")";
}
int main(int argc, char **argv) {
  try {
    if (argc != 3)
      throw runtime_error(
          "Usage: auth-correspondence <bound> <completion|aliveness|agreement|injective>");
    string num = argv[1], kind = argv[2];
    if (num.empty() || num.size() > 2)
      throw runtime_error("Invalid bound");
    for (char c : num)
      if (!isdigit(static_cast<unsigned char>(c)))
        throw runtime_error("Invalid bound");
    int k = stoi(num);
    if (k < 0 || k > 24 ||
        (kind != "completion" && kind != "aliveness" && kind != "agreement" && kind != "injective"))
      throw runtime_error("Unsupported query");
    vector<Event> es;
    set<pair<int, int>> unique;
    string line;
    while (getline(cin, line)) {
      if (line.empty())
        continue;
      istringstream s(line);
      Event e;
      string extra;
      if (!(s >> e.type >> e.component >> e.label >> e.data) || s >> extra ||
          (e.type != 'R' && e.type != 'C') || e.component < 0 || e.component > 1 || e.label < 1 ||
          e.label > 22 || e.data.empty() || !unique.insert({e.component, e.label}).second)
        throw runtime_error("Invalid event map");
      es.push_back(e);
    }
    if (es.empty() || es.size() > 24)
      throw runtime_error("Invalid event map size");
    vector<string> bad;
    for (int d = 1; d <= k; ++d) {
      for (auto &c : es) {
        if (c.type != 'C')
          continue;
        if (kind == "completion") {
          bad.push_back(at(c, d));
          continue;
        }
        vector<string> runs, commits;
        for (const auto &e : es) {
          bool matching = (kind == "aliveness" || e.data == c.data);
          if (!matching)
            continue;
          if (e.type == 'R')
            for (int i = 1; i < d; ++i)
              runs.push_back(at(e, i));
          if (e.type == 'C' && kind == "injective")
            for (int i = 1; i <= d; ++i)
              commits.push_back(at(e, i));
        }
        string failure;
        if (kind == "injective") {
          auto count = [](const vector<string> &terms) {
            vector<string> xs;
            for (auto &t : terms)
              xs.push_back("(ite " + t + " 1 0)");
            return combine("+", xs, "0");
          };
          failure = "(> " + count(commits) + " " + count(runs) + ")";
        } else
          failure = "(not " + combine("or", runs, "false") + ")";
        bad.push_back("(and " + at(c, d) + " " + failure + ")");
      }
    }
    cout << "(assert " << combine("or", bad, "false") << ")\n";
  } catch (const exception &e) {
    cerr << e.what() << '\n';
    return 1;
  }
  return 0;
}
