**实时记录搭建到完成全过程**

**.env.example** 文件是环境变量模板文件，一般和 .env配合使用，作用是把项目需要哪些环境变量写清楚，但不放真实敏感值，可git

**.env**文件呢是实际存放环境变量真实值的文件，程序运行时读它，禁止 git（本地/服务器上自己创建，被.gitignore忽略）

**.gitignore**告诉git哪些文件/目录不要纳入版本控制，也就是不要 git add、不要提交、不要出现在 git status 的未跟踪列表里面

**探活语句**：就是发给数据库的一条最轻量查询，用来确认“这条连接/这个数据库现在还活着、还能正常响应”，它不查业务数据，只验证连通性。

**ping命令的作用**:它是网络层的连通性探测工具，向目标主机发送ICMP Echo Request，看对方是否回 Echo Reply，从而判断“这台机器网络通不通、延迟多少、丢不丢包”。
注意点：ping只能验证网络层可达，不验证端口与业务。

如图，我ping我自己的网站：
```angular2html
PS C:\Users\如玧> ping jianglai520.com

正在 Ping jianglai520.com [76.76.21.241] 具有 32 字节的数据:
来自 76.76.21.241 的回复: 字节=32 时间=109ms TTL=240
来自 76.76.21.241 的回复: 字节=32 时间=115ms TTL=240
来自 76.76.21.241 的回复: 字节=32 时间=98ms TTL=240
来自 76.76.21.241 的回复: 字节=32 时间=99ms TTL=240

76.76.21.241 的 Ping 统计信息:
    数据包: 已发送 = 4，已接收 = 4，丢失 = 0 (0% 丢失)，
往返行程的估计时间(以毫秒为单位):
    最短 = 98ms，最长 = 115ms，平均 = 105ms
```

该返回证明了DNS解析正常，网络层可达，链路稳定，0%丢包率，托管在vercel（从IP和TTL推断）
TTL（生存时间）是IP数据包头部的一个字段，表示“这个包还能经过多少个路由器”。每经过一个路由器就-1，减到0就丢弃，防止数据包在网络里无限循环。


**什么是Alembic？**
python的数据库迁移工具，专门用于配合SQLAlchemy管理数据库结构的变更

核心功能是：可以向数据库发送 **alter语句**来**修改表结构**。

**什么是ORM**？ ORM全称是 Object-Relational Mapping（对象关系映射），用于在面向对象语言和关系型数据库之间建立映射关系，
它让你用操作对象的方式操作数据库，而不必直接写 SQL。

优点：提高开发效率，减少重复SQL；代码与数据库解耦，切换数据库更加容易

**什么是SQLAlchemy**
是python中生态最强大的ORM库，没有之一，定位是“数据库工具包” + “ORM”

总结：ORM是用对象操作数据库的思想，SQLAlchemy是python中实现这一思想最成熟、功能最全的工具！


**本地如何进入 MySQL数据库**
```angular2html
PS C:\Users\如玧\Desktop> mysql -h 127.0.0.1 -u newsmind -p newsmind
Enter password: ******
Welcome to the MySQL monitor.  Commands end with ; or \g.
Your MySQL connection id is 64
Server version: 8.0.45 MySQL Community Server - GPL

Copyright (c) 2000, 2026, Oracle and/or its affiliates.

Oracle is a registered trademark of Oracle Corporation and/or its
affiliates. Other names may be trademarks of their respective
owners.

Type 'help;' or '\h' for help. Type '\c' to clear the current input statement.

mysql>
```

```angular2html

部分	            含义
mysql	        启动 MySQL 命令行客户端程序
-h 127.0.0.1	主机地址(host)。指定要连接的 MySQL 服务器在本机(127.0.0.1 即 localhost)
-u newsmind	    用户名(user)。用 newsmind 这个账号登录
-p	            提示输入密码(password)。单独写 -p(后面不加密码),系统会提示 Enter password: 再让你输入,输入时不显示字符
newsmind	    位于最后、不属于任何选项的这个词是数据库名。意思是登录后直接切换到 newsmind 这个数据库作为当前库
```

**什么是ruff**

在本项目中，它的作用是代码检查和格式化工具


**SQLAlchemy与Alembic的核心关系**

SQLAlchemy是ORM（对象关系映射）的工具，用python类来定义数据库表，并通过它来增删改查数据。

Alembic是数据库迁移工具。当你修改了SQLAlchemy的模型代码，Alembic能自动检测到变化，并生成一个可执行、可回滚的版本脚本，用来更新真实的数据库表结构，不需要你自己手动去数据库里敲 alter table 语句。


**python的MRO**：

多继承时属性和方法的查找顺序。

当子类调用一个方法时，python沿MRO列表从左到右依次查找，找到第一个匹配的就停止。




