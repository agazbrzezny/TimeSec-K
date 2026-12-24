/* Author: Andrzej Zbrzezny (c) 2006 */
/* Released under the terms of the license contained in the file LICENSE */

#include <iostream>
#include <vector>
#include <stack>
#include <string>
#include <functional>
#include <algorithm>
#include <cassert>
#include "efoform.h"
#include "target.h"

using std::cout, std::cerr, std::endl, std::flush;
using std::string, std::vector, std::stack;
using std::max;

static EfoOper oper(const string& ops)
{
    if (ops[0] == 'f') {
        return opFalse;
    }
    if (ops[0] == 't') {
        return opTrue;
    }
    if (ops[0] == 'p') {
        return opVar;
    }
    if (ops[0] == '~') {
        return opNeg;
    }
    if (ops[0] == '&') {
        return opCon;
    }
    if (ops[0] == '+') {
        return opDis;
    }
    if (ops[0] == 'E') {
        switch (ops[1]) {
            case 'F' :
                return opEF;
                break;
            default :
                return opErr;
        }
    }
    return opErr;
}

static string operStr(EfoOper op)
{
    const string ops[] = {
        "f", "t", "p", "~", "&", "+",
        "EF", "###"
    };
    if (op >= 0 && op <= opErr) {
        return ops[op];
    }
    return "$$$";
}
    
Node::Node(EfoOper op, int varNr, Node* left, Node* right)
    : op(op), varNr(varNr), left(left), right(right)
{
    assert(op >= 0 && op < opErr);
}

EfoForm::EfoForm(const string& f) : f(f)
{
    tree = buildTree();
}

Node* EfoForm::buildTree() const
{
    cerr << "Bulding tree for formula: " << f << endl; 
    cerr << flush;
    stack< Node* > st;
    Node *left, *right;
    EfoOper op;
    size_t j = 0;
    while (j < f.length()) {
        if (f[j] == 'f') {
            string ops = f.substr(j, 1);
            ++j;
            Node *node = new Node(oper(ops), 0);
            st.push(node);
        } else if (f[j] == 't') {
            string ops = f.substr(j, 1);
            ++j;
            Node *node = new Node(oper(ops), 0);
            st.push(node);
        } else if (f[j] == 'p') {
            string ops = f.substr(j, 1);
            ++j;
            int value = 0;
            while (f[j] >= '0' && f[j] <= '9') {
                value = (value * 10) + (f[j] - '0');
                ++j;
            }
            Node *node = new Node(oper(ops), value);
            st.push(node);
        } else if (f[j] == '~') {
            left = st.top();
            st.pop();
            op = oper(f.substr(j, 1));
            ++j;
            Node *node = new Node(opNeg, 0, left, 0);
            st.push(node);
        } else if (f[j] == '&' || f[j] == '+') {
            right = st.top();
            st.pop();
            left = st.top();
            st.pop();
            op = oper(f.substr(j, 1));
            ++j;
            Node *node = new Node(op, 0, left, right);
            st.push(node);
        } else if (f[j] == 'E') {
            ++j;
            if (f[j] == 'U') {
                right = st.top();
                st.pop();
                left = st.top();
                st.pop();
                op = oper(f.substr(j - 1, 2));
                ++j;
                Node *node = new Node(op, 0, left, right);
                st.push(node);
            } else if (f[j] == 'G' || f[j] == 'X'  || f[j] == 'F') {
                left = st.top();
                st.pop();
                op = oper(f.substr(j - 1, 2));
                ++j;
                Node *node = new Node(op, 0, left, 0);
                st.push(node);
            }
        }
    }
    return st.top();
}

EfoForm::~EfoForm()
{
    destroyTree(this->tree);
    this->tree = nullptr;
}

void EfoForm::destroyTree(Node* node) const
{
    if (node) {
        if (node->left) {
            destroyTree(node->left);
            node->left = nullptr;
        }
        if (node->right) {
            destroyTree(node->right);
            node->right = nullptr;
        }
        delete node;
    }
}

void EfoForm::createVarNumbers(SetOfInt& sos) const
{
    sos.clear();
    size_t j = 0;
    while (j < f.length()) {
        if (f[j] == 'p') {
            ++j;
            int value = 0;
            while (f[j] >= '0' && f[j] <= '9') {
                value = (value * 10) + (f[j] - '0');
                ++j;
            }
            sos.insert(value);
        } else {
            ++j;
        }
    }
}

size_t EfoForm::length() const
{
    size_t len = 0;
    for (size_t i = 0; i < f.length(); ++i) {
        if (f[i] == '&' || f[i] == '+' || f[i] == 'C' || f[i] == 'D'
                || f[i] == 'G' || f[i] == 'X' || f[i] == 'U' || f[i] == 'F') {
            ++len;
        }
    }
    return len;
}

void EfoForm::show() const
{
    cout << f << endl;
    cout << endl;
}

void EfoForm::showPreOrder() const
{
    Node* tree = buildTree();
    preOrder(tree);
    destroyTree(tree);
}

void EfoForm::preOrder(Node* node) const
{
    if (node) {
        string ops = operStr(node->op);
        cout << ops;
        if (node->op == opVar || node->op == opNeg) {
            cout << node->varNr;
        }
        preOrder(node->left);
        preOrder(node->right);
    }
}

int EfoForm::getSpecLen(int k) const
{
    Node* tree = buildTree();
    int sl = specLen(k, tree);
    destroyTree(tree);
    return sl;
}

int EfoForm::specLen(int k, Node* node) const
{
    if (node) {
        if (node->op == opFalse || node->op == opTrue || node->op == opVar || node->op == opNeg) {
            return (0);
        }
        if (node->op == opCon) {
            return (specLen(k, node->left) + specLen(k, node->right));
        }
        if (node->op == opDis) {
            return (max(specLen(k, node->left), specLen(k, node->right)));
        }
        if (node->op == opEF) {
            return ((k + 1) * specLen(k, node->left) + 1);
        }
    }
    return 0;
}

