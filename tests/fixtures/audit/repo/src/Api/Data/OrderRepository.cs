using System.Data;

namespace Api.Data;

public record Order(int Id, string Status, decimal Total);

public class OrderRepository
{
    private readonly IDbConnection _conn;

    public OrderRepository(IDbConnection conn)
    {
        _conn = conn;
    }

    public Order? Find(int id)
    {
        using var cmd = _conn.CreateCommand();
        cmd.CommandText = "SELECT id, status, total FROM orders WHERE id = @id";
        var p = cmd.CreateParameter();
        p.ParameterName = "@id";
        p.Value = id;
        cmd.Parameters.Add(p);
        using var reader = cmd.ExecuteReader();
        return reader.Read() ? new Order(reader.GetInt32(0), reader.GetString(1), reader.GetDecimal(2)) : null;
    }

    public void Cancel(int id)
    {
        using var cmd = _conn.CreateCommand();
        cmd.CommandText = "UPDATE orders SET status = 'cancelled' WHERE id = @id";
        var p = cmd.CreateParameter();
        p.ParameterName = "@id";
        p.Value = id;
        cmd.Parameters.Add(p);
        cmd.ExecuteNonQuery();
    }
}
